"""
UserMemoryStore — 多用户版 Hermes MemoryStore

设计完全对齐 hermes-agent/tools/memory_tool.py，存储层换成 MySQL UserMemory 表。

两个 Store（与 Hermes 完全对应）：
  - 'memory': AI 对该用户的观察笔记，上限 MEMORY_CHAR_LIMIT 字符
  - 'user':   用户画像，上限 USER_CHAR_LIMIT 字符

Frozen Snapshot 模式（与 Hermes 完全对应）：
  - load() 时从 DB 读取并冻结快照
  - 冻结快照注入 system prompt，整个对话生命周期不变（保护 prefix cache）
  - AI 调用 memory 工具 → 立即写 DB，但不改当前对话的 system prompt
  - 下次对话开始时重新 load()，读取最新状态
"""

MEMORY_CHAR_LIMIT = 2200
USER_CHAR_LIMIT   = 1375
ENTRY_DELIMITER   = "\n§\n"


class UserMemoryStore:
    """单个用户的记忆存储，每次对话开始时实例化并调用 load()。"""

    def __init__(self, user_id: int):
        self.user_id  = user_id
        self._entries = {'memory': [], 'user': []}
        # 冻结快照：load() 之后整个对话不再变化，保证 system prompt 前缀稳定
        self._snapshot = {'memory': '', 'user': ''}

    # ── 对话开始时调用一次 ──────────────────────────────────────────
    def load(self):
        """从数据库加载所有 entry，生成冻结快照。"""
        try:
            from app.models.user_info import UserMemory
            rows = UserMemory.query.filter_by(user_id=self.user_id).all()
            for store_type in ('memory', 'user'):
                entries = [r.content for r in rows if r.store_type == store_type]
                self._entries[store_type] = _dedup(entries)
                self._snapshot[store_type] = self._render_block(store_type, self._entries[store_type])
        except Exception as e:
            print(f"[UserMemoryStore] load 失败（user_id={self.user_id}）: {e}")

    # ── 注入 system prompt（使用冻结快照）──────────────────────────
    def format_for_system_prompt(self) -> str:
        """返回供 system prompt 使用的记忆块，整个对话固定不变。"""
        parts = []
        if self._snapshot['user']:
            parts.append(self._snapshot['user'])
        if self._snapshot['memory']:
            parts.append(self._snapshot['memory'])
        return "\n\n".join(parts)

    def is_empty(self) -> bool:
        return not self._snapshot['user'] and not self._snapshot['memory']

    # ── AI 工具调用 ─────────────────────────────────────────────────

    def add(self, store_type: str, content: str) -> dict:
        """新增一条 entry。"""
        content = content.strip()
        if not content:
            return {'success': False, 'error': '内容不能为空'}
        if store_type not in ('memory', 'user'):
            return {'success': False, 'error': f"target 必须是 'memory' 或 'user'，收到: {store_type}"}

        entries = self._entries[store_type]
        limit   = self._limit(store_type)

        if content in entries:
            return self._ok(store_type, '条目已存在（未重复添加）')

        projected = entries + [content]
        if len(ENTRY_DELIMITER.join(projected)) > limit:
            used = len(ENTRY_DELIMITER.join(entries))
            return {
                'success': False,
                'error': (
                    f"记忆已用 {used}/{limit} 字符，"
                    f"新条目需 {len(content)} 字符，超出上限。"
                    f"请先用 replace 或 remove 清理旧条目。"
                ),
                'current_entries': entries,
            }

        try:
            from app.models.user_info import UserMemory
            from app.extensions import db
            row = UserMemory(user_id=self.user_id, store_type=store_type, content=content)
            db.session.add(row)
            db.session.commit()
        except Exception as e:
            return {'success': False, 'error': f'写入数据库失败: {e}'}

        # 更新 live state（快照不动，下次对话才刷新）
        self._entries[store_type].append(content)
        return self._ok(store_type, '已添加')

    def replace(self, store_type: str, old_text: str, new_content: str) -> dict:
        """找到包含 old_text 的 entry，替换为 new_content。"""
        old_text    = (old_text or '').strip()
        new_content = (new_content or '').strip()
        if not old_text:
            return {'success': False, 'error': 'old_text 不能为空'}
        if not new_content:
            return {'success': False, 'error': 'content 不能为空，如需删除请用 remove'}

        try:
            from app.models.user_info import UserMemory
            from app.extensions import db
            rows    = UserMemory.query.filter_by(user_id=self.user_id, store_type=store_type).all()
            matches = [r for r in rows if old_text in r.content]
        except Exception as e:
            return {'success': False, 'error': f'查询数据库失败: {e}'}

        if not matches:
            return {'success': False, 'error': f'未找到包含 "{old_text}" 的条目'}
        if len(matches) > 1:
            return {
                'success': False,
                'error': f'找到 {len(matches)} 条匹配，请使用更精确的 old_text',
                'matches': [r.content[:80] for r in matches],
            }

        # 字符上限校验
        entries = self._entries[store_type]
        limit   = self._limit(store_type)
        test    = [new_content if old_text in e else e for e in entries]
        if len(ENTRY_DELIMITER.join(test)) > limit:
            return {'success': False, 'error': f'替换后超出 {limit} 字符上限，请缩短内容'}

        try:
            matches[0].content = new_content
            db.session.commit()
        except Exception as e:
            return {'success': False, 'error': f'更新数据库失败: {e}'}

        self._entries[store_type] = [
            new_content if old_text in e else e for e in entries
        ]
        return self._ok(store_type, '已替换')

    def remove(self, store_type: str, old_text: str) -> dict:
        """删除包含 old_text 的 entry。"""
        old_text = (old_text or '').strip()
        if not old_text:
            return {'success': False, 'error': 'old_text 不能为空'}

        try:
            from app.models.user_info import UserMemory
            from app.extensions import db
            rows    = UserMemory.query.filter_by(user_id=self.user_id, store_type=store_type).all()
            matches = [r for r in rows if old_text in r.content]
        except Exception as e:
            return {'success': False, 'error': f'查询数据库失败: {e}'}

        if not matches:
            return {'success': False, 'error': f'未找到包含 "{old_text}" 的条目'}
        if len(matches) > 1:
            return {
                'success': False,
                'error': f'找到 {len(matches)} 条匹配，请使用更精确的 old_text',
                'matches': [r.content[:80] for r in matches],
            }

        try:
            db.session.delete(matches[0])
            db.session.commit()
        except Exception as e:
            return {'success': False, 'error': f'删除数据库记录失败: {e}'}

        self._entries[store_type] = [
            e for e in self._entries[store_type] if old_text not in e
        ]
        return self._ok(store_type, '已删除')

    # ── 内部工具 ────────────────────────────────────────────────────

    def _limit(self, store_type: str) -> int:
        return USER_CHAR_LIMIT if store_type == 'user' else MEMORY_CHAR_LIMIT

    def _render_block(self, store_type: str, entries: list) -> str:
        """生成注入 system prompt 的文本块，格式与 Hermes 对齐。"""
        if not entries:
            return ''
        limit   = self._limit(store_type)
        content = ENTRY_DELIMITER.join(entries)
        pct     = min(100, int(len(content) / limit * 100))
        if store_type == 'user':
            header = f'用户画像 (USER PROFILE) [{pct}% — {len(content)}/{limit} 字符]'
        else:
            header = f'AI 记忆笔记 (MEMORY) [{pct}% — {len(content)}/{limit} 字符]'
        sep = '═' * 44
        return f'{sep}\n{header}\n{sep}\n{content}'

    def _ok(self, store_type: str, msg: str) -> dict:
        entries = self._entries[store_type]
        used    = len(ENTRY_DELIMITER.join(entries)) if entries else 0
        limit   = self._limit(store_type)
        return {
            'success': True,
            'message': msg,
            'entries': entries,
            'usage':   f'{used}/{limit} 字符',
        }


# ── 工具函数 ────────────────────────────────────────────────────────

def _dedup(lst: list) -> list:
    """去重，保持首次出现顺序。"""
    seen, result = set(), []
    for item in lst:
        if item not in seen:
            seen.add(item)
            result.append(item)
    return result
