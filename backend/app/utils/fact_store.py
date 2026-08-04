"""
FactStore — 结构化事实库（对齐 Hermes Holographic 插件）

架构对齐：
  - FactStore   ← Holographic store.py MemoryStore（MySQL 替代 SQLite）
  - FactRetriever ← Holographic retrieval.py FactRetriever（MySQL FULLTEXT 替代 FTS5）
  - 去掉 HRR 向量部分（依赖 numpy，中文场景价值有限，用 MySQL 实体关联查询替代）
  - auto_extract 升级为 MiniMax LLM 提取（Hermes 原版用 regex）

两个工具（对齐 Hermes FACT_STORE_SCHEMA / FACT_FEEDBACK_SCHEMA）：
  - fact_store: add / search / probe / related / reason / contradict / update / remove / list
  - fact_feedback: helpful / unhelpful（训练 trust_score）

trust_score 机制（完全对齐 Hermes）：
  - 新增默认值：0.5
  - helpful  → +0.05（上限 1.0）
  - unhelpful → -0.10（下限 0.0）
  - 检索时默认过滤 trust < 0.3 的事实
  - retrieval_count 每次检索自增
"""

import json
import re
import threading
from datetime import datetime, timedelta
from typing import List, Optional, Dict, Any

# 信任分调整常量（对齐 Hermes store.py）
_HELPFUL_DELTA   =  0.05
_UNHELPFUL_DELTA = -0.10
_TRUST_MIN       =  0.0
_TRUST_MAX       =  1.0
_DEFAULT_TRUST   =  0.5
_MIN_TRUST_THRESHOLD = 0.3

# 实体提取 Regex（对齐 Hermes store.py，扩展中文支持）
_RE_QUOTED_ZH    = re.compile(r'[「『【《"]([\u4e00-\u9fff\w\s]{1,30})[」』】》"]')
_RE_CAPITALIZED  = re.compile(r'\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)+)\b')
_RE_DOUBLE_QUOTE = re.compile(r'"([^"]{1,50})"')
_RE_SINGLE_QUOTE = re.compile(r"'([^']{1,50})'")
_RE_AKA          = re.compile(
    r'(\w+(?:\s+\w+)*)\s+(?:aka|也叫|又称|即)\s+(\w+(?:\s+\w+)*)',
    re.IGNORECASE,
)


def _clamp_trust(value: float) -> float:
    return max(_TRUST_MIN, min(_TRUST_MAX, value))


def _beijing_now() -> datetime:
    return datetime.utcnow() + timedelta(hours=8)


# ══════════════════════════════════════════════════════════════════════════════
# FactStore — 存储层（对齐 Hermes MemoryStore）
# ══════════════════════════════════════════════════════════════════════════════

class FactStore:
    """
    MySQL 版结构化事实存储。每个用户独立的事实空间。
    线程安全（依赖 SQLAlchemy session 管理）。
    """

    def __init__(self, user_id: int):
        self.user_id = user_id

    # ── 写操作 ───────────────────────────────────────────────────────────────

    def add_fact(
        self,
        content: str,
        category: str = 'general',
        tags: str = '',
        source: str = 'manual',
    ) -> dict:
        """
        新增一条事实。重复内容（相同 user_id + content 前100字）拒绝写入。
        自动提取实体并建立关联。
        返回 {'fact_id': int, 'status': 'added'|'duplicate'}。
        对齐 Hermes add_fact()。
        """
        content = content.strip()
        if not content:
            return {'success': False, 'error': '事实内容不能为空'}

        from app.extensions import db
        from app.models.fact import Fact, Entity, FactEntity

        # 重复检测（content 前 200 字符匹配，防止全文比较太慢）
        existing = Fact.query.filter_by(user_id=self.user_id).filter(
            Fact.content.like(content[:200] + '%')
        ).first()
        if existing and existing.content.strip() == content:
            return {'success': True, 'fact_id': existing.id, 'status': 'duplicate', 'message': '事实已存在'}

        fact = Fact(
            user_id=self.user_id,
            content=content,
            category=category,
            tags=tags,
            trust_score=_DEFAULT_TRUST,
            source=source,
            created_at=_beijing_now(),
            updated_at=_beijing_now(),
        )
        db.session.add(fact)
        db.session.flush()  # 获取 fact.id

        # 实体提取 + 关联（对齐 Hermes _extract_entities + _link_fact_entity）
        entity_names = self._extract_entities(content)
        for name in entity_names:
            entity_id = self._resolve_entity(name)
            if entity_id:
                link = FactEntity(fact_id=fact.id, entity_id=entity_id)
                db.session.merge(link)

        db.session.commit()
        return {'success': True, 'fact_id': fact.id, 'status': 'added'}

    def update_fact(
        self,
        fact_id: int,
        content: str = None,
        trust_delta: float = None,
        tags: str = None,
        category: str = None,
    ) -> dict:
        """部分更新一条事实。trust_delta 会被 clamp 到 [0,1]。对齐 Hermes update_fact()。"""
        from app.extensions import db
        from app.models.fact import Fact, FactEntity

        fact = Fact.query.filter_by(id=fact_id, user_id=self.user_id).first()
        if not fact:
            return {'success': False, 'error': f'事实 {fact_id} 不存在'}

        if content is not None:
            fact.content = content.strip()
            # 重新提取实体
            FactEntity.query.filter_by(fact_id=fact_id).delete()
            for name in self._extract_entities(fact.content):
                eid = self._resolve_entity(name)
                if eid:
                    db.session.merge(FactEntity(fact_id=fact_id, entity_id=eid))

        if trust_delta is not None:
            fact.trust_score = _clamp_trust(fact.trust_score + trust_delta)
        if tags is not None:
            fact.tags = tags
        if category is not None:
            fact.category = category

        fact.updated_at = _beijing_now()
        db.session.commit()
        return {'success': True, 'fact_id': fact_id, 'updated': True}

    def remove_fact(self, fact_id: int) -> dict:
        """删除一条事实及其实体关联。对齐 Hermes remove_fact()。"""
        from app.extensions import db
        from app.models.fact import Fact

        fact = Fact.query.filter_by(id=fact_id, user_id=self.user_id).first()
        if not fact:
            return {'success': False, 'error': f'事实 {fact_id} 不存在'}

        db.session.delete(fact)
        db.session.commit()
        return {'success': True, 'fact_id': fact_id, 'removed': True}

    def record_feedback(self, fact_id: int, helpful: bool) -> dict:
        """
        记录反馈，调整 trust_score。
        helpful=True  → +0.05，helpful_count+1
        helpful=False → -0.10
        对齐 Hermes record_feedback()。
        """
        from app.extensions import db
        from app.models.fact import Fact

        fact = Fact.query.filter_by(id=fact_id, user_id=self.user_id).first()
        if not fact:
            return {'success': False, 'error': f'事实 {fact_id} 不存在'}

        old_trust = fact.trust_score
        delta = _HELPFUL_DELTA if helpful else _UNHELPFUL_DELTA
        fact.trust_score = _clamp_trust(old_trust + delta)
        if helpful:
            fact.helpful_count = (fact.helpful_count or 0) + 1
        fact.updated_at = _beijing_now()
        db.session.commit()

        return {
            'success': True,
            'fact_id': fact_id,
            'old_trust': round(old_trust, 3),
            'new_trust': round(fact.trust_score, 3),
            'helpful_count': fact.helpful_count,
        }

    # ── 读操作 ───────────────────────────────────────────────────────────────

    def list_facts(
        self,
        category: str = None,
        min_trust: float = 0.0,
        limit: int = 20,
    ) -> List[dict]:
        """按 trust_score 降序列举事实。对齐 Hermes list_facts()。"""
        from app.models.fact import Fact

        q = Fact.query.filter_by(user_id=self.user_id).filter(
            Fact.trust_score >= min_trust
        )
        if category:
            q = q.filter_by(category=category)
        facts = q.order_by(Fact.trust_score.desc()).limit(limit).all()
        return [self._fact_to_dict(f) for f in facts]

    # ── 实体工具 ─────────────────────────────────────────────────────────────

    def _extract_entities(self, text: str) -> List[str]:
        """
        从文本提取实体候选词。
        支持中文引号、英文大写短语、引号包围词、aka 模式。
        对齐 Hermes _extract_entities()，扩展中文支持。
        """
        seen = set()
        candidates = []

        def _add(name: str):
            s = name.strip()
            if s and len(s) >= 2 and s.lower() not in seen:
                seen.add(s.lower())
                candidates.append(s)

        for m in _RE_QUOTED_ZH.finditer(text):
            _add(m.group(1))
        for m in _RE_CAPITALIZED.finditer(text):
            _add(m.group(1))
        for m in _RE_DOUBLE_QUOTE.finditer(text):
            _add(m.group(1))
        for m in _RE_SINGLE_QUOTE.finditer(text):
            _add(m.group(1))
        for m in _RE_AKA.finditer(text):
            _add(m.group(1))
            _add(m.group(2))

        return candidates

    def _resolve_entity(self, name: str) -> Optional[int]:
        """
        按名字或别名查找实体，不存在则创建。
        对齐 Hermes _resolve_entity()。
        返回 entity_id。
        """
        from app.extensions import db
        from app.models.fact import Entity

        # 精确匹配
        entity = Entity.query.filter_by(user_id=self.user_id, name=name).first()
        if entity:
            return entity.id

        # 别名匹配（逗号分隔存储）
        all_entities = Entity.query.filter_by(user_id=self.user_id).all()
        for e in all_entities:
            if e.aliases:
                alias_list = [a.strip() for a in e.aliases.split(',')]
                if name in alias_list:
                    return e.id

        # 新建
        try:
            entity = Entity(
                user_id=self.user_id,
                name=name,
                created_at=_beijing_now(),
            )
            db.session.add(entity)
            db.session.flush()
            return entity.id
        except Exception:
            db.session.rollback()
            # 并发创建时可能冲突，重新查一次
            entity = Entity.query.filter_by(user_id=self.user_id, name=name).first()
            return entity.id if entity else None

    @staticmethod
    def _fact_to_dict(fact) -> dict:
        return {
            'fact_id': fact.id,
            'content': fact.content,
            'category': fact.category,
            'tags': fact.tags or '',
            'trust_score': round(fact.trust_score, 3),
            'retrieval_count': fact.retrieval_count or 0,
            'helpful_count': fact.helpful_count or 0,
            'source': fact.source or 'manual',
            'created_at': fact.created_at.strftime('%Y-%m-%d %H:%M') if fact.created_at else '',
        }


# ══════════════════════════════════════════════════════════════════════════════
# FactRetriever — 检索层（对齐 Hermes FactRetriever）
# ══════════════════════════════════════════════════════════════════════════════

class FactRetriever:
    """
    MySQL 版事实检索器。
    提供 search / probe / related / reason / contradict 五种检索模式。
    对齐 Hermes retrieval.py FactRetriever，用 MySQL FULLTEXT 替代 FTS5+BM25。
    """

    def __init__(self, store: FactStore):
        self.store = store

    def search(
        self,
        query: str,
        category: str = None,
        min_trust: float = _MIN_TRUST_THRESHOLD,
        limit: int = 10,
    ) -> List[dict]:
        """
        关键词全文检索。
        对齐 Hermes FactRetriever.search()，MySQL FULLTEXT 替代 FTS5。
        检索后自增 retrieval_count。
        """
        from app.extensions import db as sqldb
        from app.models.fact import Fact
        from sqlalchemy import text

        query = (query or '').strip()
        if not query:
            return []

        user_id = self.store.user_id

        # 判断是否布尔语法
        _BOOL_MARKERS = ('+', '-', '"', '*', '(', ')')
        use_boolean = any(c in query for c in _BOOL_MARKERS)
        mode = 'IN BOOLEAN MODE' if use_boolean else 'IN NATURAL LANGUAGE MODE'

        try:
            cat_clause = 'AND f.category = :category' if category else ''
            sql = f"""
                SELECT f.id, f.content, f.category, f.tags,
                       f.trust_score, f.retrieval_count, f.helpful_count,
                       f.source, f.created_at
                FROM facts f
                WHERE f.user_id = :user_id
                  AND f.trust_score >= :min_trust
                  AND MATCH(f.content, f.tags) AGAINST(:query {mode})
                  {cat_clause}
                ORDER BY MATCH(f.content, f.tags) AGAINST(:query {mode}) DESC,
                         f.trust_score DESC
                LIMIT :limit
            """
            params = {'user_id': user_id, 'min_trust': min_trust, 'query': query, 'limit': limit}
            if category:
                params['category'] = category

            rows = sqldb.session.execute(text(sql), params).fetchall()
            results = []
            ids = []
            for r in rows:
                d = dict(r._mapping)
                d['fact_id'] = d.pop('id')
                if 'created_at' in d and d['created_at']:
                    d['created_at'] = str(d['created_at'])[:16]
                results.append(d)
                ids.append(d['fact_id'])

            # 自增 retrieval_count（对齐 Hermes）
            if ids:
                placeholders = ','.join(str(i) for i in ids)
                sqldb.session.execute(
                    text(f'UPDATE facts SET retrieval_count = retrieval_count + 1 WHERE id IN ({placeholders})')
                )
                sqldb.session.commit()

            return results

        except Exception as e:
            print(f'[FactRetriever.search] 失败，降级 LIKE: {e}')
            return self._search_fallback(query, category, min_trust, limit)

    def probe(
        self,
        entity: str,
        category: str = None,
        min_trust: float = _MIN_TRUST_THRESHOLD,
        limit: int = 10,
    ) -> List[dict]:
        """
        查询某个实体关联的所有事实。
        对齐 Hermes FactRetriever.probe()。
        """
        from app.extensions import db as sqldb
        from sqlalchemy import text

        user_id = self.store.user_id

        try:
            cat_clause = 'AND f.category = :category' if category else ''
            sql = f"""
                SELECT f.id, f.content, f.category, f.tags,
                       f.trust_score, f.retrieval_count, f.helpful_count,
                       f.source, f.created_at
                FROM facts f
                JOIN fact_entities fe ON fe.fact_id = f.id
                JOIN entities e ON e.id = fe.entity_id
                WHERE f.user_id = :user_id
                  AND f.trust_score >= :min_trust
                  AND (e.name = :entity OR e.aliases LIKE :alias_pat)
                  {cat_clause}
                ORDER BY f.trust_score DESC
                LIMIT :limit
            """
            params = {
                'user_id': user_id, 'min_trust': min_trust,
                'entity': entity, 'alias_pat': f'%{entity}%', 'limit': limit
            }
            if category:
                params['category'] = category

            rows = sqldb.session.execute(text(sql), params).fetchall()
            results = []
            for r in rows:
                d = dict(r._mapping)
                d['fact_id'] = d.pop('id')
                if 'created_at' in d and d['created_at']:
                    d['created_at'] = str(d['created_at'])[:16]
                results.append(d)
            return results
        except Exception as e:
            print(f'[FactRetriever.probe] 失败: {e}')
            return []

    def related(
        self,
        entity: str,
        category: str = None,
        min_trust: float = _MIN_TRUST_THRESHOLD,
        limit: int = 10,
    ) -> List[dict]:
        """
        查找与某实体结构上相邻的事实（同一事实中还提到了哪些其他实体）。
        对齐 Hermes FactRetriever.related()。
        """
        from app.extensions import db as sqldb
        from sqlalchemy import text

        user_id = self.store.user_id

        try:
            # 先找该实体直接关联的所有 fact_id
            entity_sql = """
                SELECT fe.fact_id
                FROM fact_entities fe
                JOIN entities e ON e.id = fe.entity_id
                WHERE e.user_id = :user_id
                  AND (e.name = :entity OR e.aliases LIKE :alias_pat)
            """
            rows = sqldb.session.execute(
                text(entity_sql),
                {'user_id': user_id, 'entity': entity, 'alias_pat': f'%{entity}%'}
            ).fetchall()
            direct_fact_ids = [r[0] for r in rows]

            if not direct_fact_ids:
                return []

            # 找这些 fact 中关联的其他实体，再找这些实体关联的其他 fact
            placeholders = ','.join(str(i) for i in direct_fact_ids)
            cat_clause = 'AND f.category = :category' if category else ''
            sql = f"""
                SELECT DISTINCT f.id, f.content, f.category, f.tags,
                       f.trust_score, f.retrieval_count, f.helpful_count,
                       f.source, f.created_at
                FROM facts f
                JOIN fact_entities fe ON fe.fact_id = f.id
                WHERE f.user_id = :user_id
                  AND f.trust_score >= :min_trust
                  AND fe.fact_id NOT IN ({placeholders})
                  AND fe.entity_id IN (
                    SELECT entity_id FROM fact_entities
                    WHERE fact_id IN ({placeholders})
                  )
                  {cat_clause}
                ORDER BY f.trust_score DESC
                LIMIT :limit
            """
            params = {'user_id': user_id, 'min_trust': min_trust, 'limit': limit}
            if category:
                params['category'] = category

            rows = sqldb.session.execute(text(sql), params).fetchall()
            results = []
            for r in rows:
                d = dict(r._mapping)
                d['fact_id'] = d.pop('id')
                if 'created_at' in d and d['created_at']:
                    d['created_at'] = str(d['created_at'])[:16]
                results.append(d)
            return results
        except Exception as e:
            print(f'[FactRetriever.related] 失败: {e}')
            return []

    def reason(
        self,
        entities: List[str],
        category: str = None,
        min_trust: float = _MIN_TRUST_THRESHOLD,
        limit: int = 10,
    ) -> List[dict]:
        """
        组合推理：找同时关联多个实体的事实。
        对齐 Hermes FactRetriever.reason()（替代 HRR 组合运算）。
        """
        from app.extensions import db as sqldb
        from sqlalchemy import text

        if not entities:
            return []

        user_id = self.store.user_id

        try:
            # 对每个实体找其 entity_id 集合
            entity_ids_per = []
            for ename in entities:
                rows = sqldb.session.execute(
                    text("""
                        SELECT e.id FROM entities e
                        WHERE e.user_id = :user_id
                          AND (e.name = :name OR e.aliases LIKE :alias_pat)
                    """),
                    {'user_id': user_id, 'name': ename, 'alias_pat': f'%{ename}%'}
                ).fetchall()
                ids = [r[0] for r in rows]
                if ids:
                    entity_ids_per.append(ids)

            if not entity_ids_per:
                return []

            # 找同时关联所有实体的 fact（HAVING COUNT DISTINCT = len(entities)）
            all_ids = [eid for ids in entity_ids_per for eid in ids]
            placeholders = ','.join(str(i) for i in all_ids)
            cat_clause = 'AND f.category = :category' if category else ''

            sql = f"""
                SELECT f.id, f.content, f.category, f.tags,
                       f.trust_score, f.retrieval_count, f.helpful_count,
                       f.source, f.created_at,
                       COUNT(DISTINCT fe.entity_id) AS matched_entities
                FROM facts f
                JOIN fact_entities fe ON fe.fact_id = f.id
                WHERE f.user_id = :user_id
                  AND f.trust_score >= :min_trust
                  AND fe.entity_id IN ({placeholders})
                  {cat_clause}
                GROUP BY f.id
                HAVING matched_entities >= :required
                ORDER BY matched_entities DESC, f.trust_score DESC
                LIMIT :limit
            """
            params = {
                'user_id': user_id, 'min_trust': min_trust,
                'required': len(entity_ids_per), 'limit': limit
            }
            if category:
                params['category'] = category

            rows = sqldb.session.execute(text(sql), params).fetchall()
            results = []
            for r in rows:
                d = dict(r._mapping)
                d['fact_id'] = d.pop('id')
                d.pop('matched_entities', None)
                if 'created_at' in d and d['created_at']:
                    d['created_at'] = str(d['created_at'])[:16]
                results.append(d)
            return results
        except Exception as e:
            print(f'[FactRetriever.reason] 失败: {e}')
            return []

    def contradict(
        self,
        category: str = None,
        min_trust: float = _MIN_TRUST_THRESHOLD,
        limit: int = 10,
    ) -> List[dict]:
        """
        找可能存在矛盾的事实对（同一实体关联的、trust 差距大的事实）。
        对齐 Hermes FactRetriever.contradict()。
        """
        from app.extensions import db as sqldb
        from sqlalchemy import text

        user_id = self.store.user_id

        try:
            cat_clause = 'AND f.category = :category' if category else ''
            # 策略：找同一实体关联的多条事实，返回 trust 最低的一批（可能与高信任事实矛盾）
            sql = f"""
                SELECT f.id, f.content, f.category, f.tags,
                       f.trust_score, f.retrieval_count, f.helpful_count,
                       f.source, f.created_at,
                       e.name AS entity_name
                FROM facts f
                JOIN fact_entities fe ON fe.fact_id = f.id
                JOIN entities e ON e.id = fe.entity_id
                WHERE f.user_id = :user_id
                  AND f.trust_score >= :min_trust
                  {cat_clause}
                  AND e.id IN (
                    SELECT entity_id FROM fact_entities fe2
                    JOIN facts f2 ON f2.id = fe2.fact_id
                    WHERE f2.user_id = :user_id
                    GROUP BY entity_id
                    HAVING COUNT(*) >= 2
                  )
                ORDER BY f.trust_score ASC
                LIMIT :limit
            """
            params = {'user_id': user_id, 'min_trust': min_trust, 'limit': limit}
            if category:
                params['category'] = category

            rows = sqldb.session.execute(text(sql), params).fetchall()
            results = []
            for r in rows:
                d = dict(r._mapping)
                d['fact_id'] = d.pop('id')
                if 'created_at' in d and d['created_at']:
                    d['created_at'] = str(d['created_at'])[:16]
                results.append(d)
            return results
        except Exception as e:
            print(f'[FactRetriever.contradict] 失败: {e}')
            return []

    def _search_fallback(
        self,
        query: str,
        category: str,
        min_trust: float,
        limit: int,
    ) -> List[dict]:
        """FULLTEXT 不可用时的降级 LIKE 搜索。"""
        from app.models.fact import Fact

        terms = query.split()[:5]
        q = Fact.query.filter_by(user_id=self.store.user_id).filter(
            Fact.trust_score >= min_trust
        )
        for term in terms:
            q = q.filter(Fact.content.like(f'%{term}%'))
        if category:
            q = q.filter_by(category=category)
        facts = q.order_by(Fact.trust_score.desc()).limit(limit).all()
        return [FactStore._fact_to_dict(f) for f in facts]


# ══════════════════════════════════════════════════════════════════════════════
# LLM 自动提取（会话结束时调用，MiniMax 替代 Hermes regex）
# ══════════════════════════════════════════════════════════════════════════════

def auto_extract_facts(
    user_id: int,
    messages: List[dict],
    provider,
    max_facts: int = 10,
) -> List[dict]:
    """
    会话结束后调用：用 MiniMax LLM 从对话中提取值得长期记忆的结构化事实。

    对齐 Hermes on_session_end → _auto_extract_facts()，
    但 Hermes 用 regex，这里改用 LLM 提取，质量更高。

    提取范围（对齐 Hermes 四个 category）：
      - user_pref: 用户偏好、习惯、喜好
      - project:   项目信息、工作相关、决策
      - tool:      工具使用模式、技术栈
      - general:   其他值得记住的事实

    返回已写入的事实列表。
    """
    if not messages:
        return []

    # 只取用户消息和助手消息，跳过工具消息（对齐 Hermes 只看 user 消息的策略，但 LLM 需要上下文）
    relevant = []
    for m in messages:
        role = m.get('role', '')
        content = m.get('content', '') or ''
        if role in ('user', 'assistant') and content and len(content) > 5:
            relevant.append({'role': role, 'content': content[:600]})  # 每条截断

    if len(relevant) < 2:  # 对话太短，不提取
        return []

    # 构建供 LLM 阅读的对话文本（最多 8000 字符）
    conv_text = '\n'.join(
        f"[{'用户' if m['role'] == 'user' else '助手'}]: {m['content']}"
        for m in relevant
    )
    if len(conv_text) > 8000:
        conv_text = conv_text[:4000] + '\n...[中间省略]...\n' + conv_text[-3000:]

    prompt = f"""请从以下对话中提取值得长期记忆的结构化事实，最多提取 {max_facts} 条。

【对话内容】
{conv_text}

【提取规则】
只提取以下四类事实（其他不提取）：
- user_pref: 用户明确表达的偏好、习惯、喜好、不喜欢的事
- project: 具体项目名称、工作任务、做出的决定、技术选型
- tool: 用户使用的工具、技术栈、工作方式
- general: 其他值得长期记住的客观事实（人名、地名、金额、时间等）

【不要提取】
- 临时性问题或一次性任务
- 已经过期的信息
- 模糊笼统的内容（如"用户想要帮助"）
- 本次对话的过程描述

请输出 JSON 数组，每条格式：
{{"content": "事实内容（一句话）", "category": "user_pref|project|tool|general", "tags": "逗号分隔的标签（可为空）"}}

只输出 JSON 数组，不要其他文字。如果没有值得提取的事实，输出空数组 []。"""

    try:
        reply, _ = provider.chat([{'role': 'user', 'content': prompt}])
        if not reply:
            return []

        # 提取 JSON
        reply = reply.strip()
        # 去掉 markdown 代码块
        reply = re.sub(r'^```(?:json)?\s*', '', reply, flags=re.MULTILINE)
        reply = re.sub(r'\s*```$', '', reply, flags=re.MULTILINE)
        reply = reply.strip()

        facts_data = json.loads(reply)
        if not isinstance(facts_data, list):
            return []

        store = FactStore(user_id)
        added = []
        for item in facts_data[:max_facts]:
            if not isinstance(item, dict) or not item.get('content'):
                continue
            content = item['content'].strip()
            category = item.get('category', 'general')
            if category not in ('user_pref', 'project', 'tool', 'general'):
                category = 'general'
            tags = item.get('tags', '')

            result = store.add_fact(content, category=category, tags=tags, source='auto')
            if result.get('status') == 'added':
                added.append({'fact_id': result['fact_id'], 'content': content, 'category': category})

        print(f'[FactStore] 自动提取: {len(added)}/{len(facts_data)} 条新事实写入 (user_id={user_id})')
        return added

    except json.JSONDecodeError as e:
        print(f'[FactStore] 自动提取 JSON 解析失败: {e}')
        return []
    except Exception as e:
        print(f'[FactStore] 自动提取失败: {e}')
        return []


# ══════════════════════════════════════════════════════════════════════════════
# 工具入口（供 _dispatch_tool 调用）
# ══════════════════════════════════════════════════════════════════════════════

def handle_fact_store(user_id: int, args: dict) -> dict:
    """
    fact_store 工具的统一入口。
    对齐 Hermes HolographicMemoryProvider._handle_fact_store()。
    """
    action = args.get('action')
    if not action:
        return {'success': False, 'error': '缺少 action 参数'}

    store = FactStore(user_id)
    retriever = FactRetriever(store)

    try:
        if action == 'add':
            content = args.get('content', '').strip()
            if not content:
                return {'success': False, 'error': 'add 操作需要 content 参数'}
            result = store.add_fact(
                content,
                category=args.get('category', 'general'),
                tags=args.get('tags', ''),
            )
            return result

        elif action == 'search':
            query = args.get('query', '').strip()
            if not query:
                return {'success': False, 'error': 'search 操作需要 query 参数'}
            results = retriever.search(
                query,
                category=args.get('category'),
                min_trust=float(args.get('min_trust', _MIN_TRUST_THRESHOLD)),
                limit=int(args.get('limit', 10)),
            )
            return {'success': True, 'results': results, 'count': len(results)}

        elif action == 'probe':
            entity = args.get('entity', '').strip()
            if not entity:
                return {'success': False, 'error': 'probe 操作需要 entity 参数'}
            results = retriever.probe(
                entity,
                category=args.get('category'),
                min_trust=float(args.get('min_trust', _MIN_TRUST_THRESHOLD)),
                limit=int(args.get('limit', 10)),
            )
            return {'success': True, 'entity': entity, 'results': results, 'count': len(results)}

        elif action == 'related':
            entity = args.get('entity', '').strip()
            if not entity:
                return {'success': False, 'error': 'related 操作需要 entity 参数'}
            results = retriever.related(
                entity,
                category=args.get('category'),
                min_trust=float(args.get('min_trust', _MIN_TRUST_THRESHOLD)),
                limit=int(args.get('limit', 10)),
            )
            return {'success': True, 'entity': entity, 'results': results, 'count': len(results)}

        elif action == 'reason':
            entities = args.get('entities', [])
            if not entities:
                return {'success': False, 'error': 'reason 操作需要 entities 列表'}
            results = retriever.reason(
                entities,
                category=args.get('category'),
                min_trust=float(args.get('min_trust', _MIN_TRUST_THRESHOLD)),
                limit=int(args.get('limit', 10)),
            )
            return {'success': True, 'entities': entities, 'results': results, 'count': len(results)}

        elif action == 'contradict':
            results = retriever.contradict(
                category=args.get('category'),
                min_trust=float(args.get('min_trust', _MIN_TRUST_THRESHOLD)),
                limit=int(args.get('limit', 10)),
            )
            return {'success': True, 'results': results, 'count': len(results)}

        elif action == 'update':
            fact_id = args.get('fact_id')
            if not fact_id:
                return {'success': False, 'error': 'update 操作需要 fact_id 参数'}
            result = store.update_fact(
                int(fact_id),
                content=args.get('content'),
                trust_delta=float(args['trust_delta']) if 'trust_delta' in args else None,
                tags=args.get('tags'),
                category=args.get('category'),
            )
            return result

        elif action == 'remove':
            fact_id = args.get('fact_id')
            if not fact_id:
                return {'success': False, 'error': 'remove 操作需要 fact_id 参数'}
            return store.remove_fact(int(fact_id))

        elif action == 'list':
            facts = store.list_facts(
                category=args.get('category'),
                min_trust=float(args.get('min_trust', 0.0)),
                limit=int(args.get('limit', 20)),
            )
            return {'success': True, 'facts': facts, 'count': len(facts)}

        else:
            return {'success': False, 'error': f'未知 action: {action}，支持 add/search/probe/related/reason/contradict/update/remove/list'}

    except Exception as e:
        import traceback
        traceback.print_exc()
        return {'success': False, 'error': str(e)}


def handle_fact_feedback(user_id: int, args: dict) -> dict:
    """fact_feedback 工具入口。对齐 Hermes _handle_fact_feedback()。"""
    fact_id = args.get('fact_id')
    action = args.get('action')
    if not fact_id or not action:
        return {'success': False, 'error': '需要 fact_id 和 action 参数'}
    if action not in ('helpful', 'unhelpful'):
        return {'success': False, 'error': 'action 必须是 helpful 或 unhelpful'}

    store = FactStore(user_id)
    return store.record_feedback(int(fact_id), helpful=(action == 'helpful'))
