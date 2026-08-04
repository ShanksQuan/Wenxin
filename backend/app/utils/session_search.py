"""
SessionSearch — 跨会话历史检索（对齐 Hermes session_search_tool.py）

流程（与 Hermes 完全一致）：
  1. MySQL FULLTEXT 搜索历史 messages（对应 Hermes SQLite FTS5）
  2. 按 conversation_id 分组，取 Top-N 个唯一会话（默认 3，上限 5）
  3. 将每个匹配会话的对话记录序列化为文本，对齐 query 位置截断
  4. 调用 LLM（小模型/主模型）并行摘要，聚焦搜索主题
  5. 返回每个会话的摘要 + 元数据（时间、消息数、预览）

与 Hermes 的差异：
  - 存储层：MySQL messages 表（替代 SQLite session DB）
  - 检索：MySQL FULLTEXT（替代 SQLite FTS5），支持中英文关键词
  - 并行摘要：threading.ThreadPoolExecutor（替代 asyncio.gather）
  - 无 parent_session 链路解析（Wenxin 无子会话机制）
  - 无 role_filter（Hermes 参数保留但中文场景较少用）
"""

import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed, TimeoutError as FuturesTimeoutError
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional

# 单个会话最多传给摘要 LLM 的字符数（对齐 Hermes MAX_SESSION_CHARS=100_000）
MAX_SESSION_CHARS: int = 60_000

# 摘要超时（秒）
SUMMARIZE_TIMEOUT: int = 30

# ══════════════════════════════════════════════════════════════════════════════
# 工具函数（对齐 Hermes session_search_tool.py 工具函数）
# ══════════════════════════════════════════════════════════════════════════════

def _format_timestamp(dt: Optional[datetime]) -> str:
    """将 datetime 对象格式化为人类可读时间，对齐 Hermes _format_timestamp。"""
    if dt is None:
        return "未知时间"
    try:
        now = datetime.utcnow() + timedelta(hours=8)
        diff = now - dt
        if diff.days == 0:
            return f"今天 {dt.strftime('%H:%M')}"
        elif diff.days == 1:
            return f"昨天 {dt.strftime('%H:%M')}"
        elif diff.days < 7:
            return f"{diff.days} 天前"
        else:
            return dt.strftime("%Y年%m月%d日 %H:%M")
    except Exception:
        return str(dt)


def _format_conversation(messages: List[Dict[str, Any]]) -> str:
    """
    将会话消息序列化为可读文本，供摘要 LLM 阅读。
    对齐 Hermes _format_conversation，工具结果超 500 字符截断。
    """
    parts = []
    for msg in messages:
        role = msg.get("role", "unknown").upper()
        content = msg.get("content") or ""

        if role == "TOOL":
            if len(content) > 500:
                content = content[:250] + "\n...[工具结果截断]...\n" + content[-250:]
            tool_name = msg.get("name", "")
            label = f"[工具:{tool_name}]" if tool_name else "[工具]"
            parts.append(f"{label}: {content}")
        elif role == "ASSISTANT":
            parts.append(f"[助手]: {content}")
        elif role == "USER":
            parts.append(f"[用户]: {content}")
        else:
            parts.append(f"[{role}]: {content}")

    return "\n\n".join(parts)


def _truncate_around_matches(full_text: str, query: str, max_chars: int = MAX_SESSION_CHARS) -> str:
    """
    对长对话文本截断，优先保留 query 命中区域。
    三级策略（对齐 Hermes _truncate_around_matches）：
      1. 整句短语匹配
      2. 所有词项在 200 字符内共现
      3. 单个词项位置（兜底）
    """
    if len(full_text) <= max_chars:
        return full_text

    text_lower = full_text.lower()
    query_lower = query.lower().strip()
    match_positions: List[int] = []

    # 1. 整句匹配
    phrase_pat = re.compile(re.escape(query_lower))
    match_positions = [m.start() for m in phrase_pat.finditer(text_lower)]

    # 2. 词项共现（200字符窗口）
    if not match_positions:
        terms = query_lower.split()
        if len(terms) > 1:
            term_positions: Dict[str, List[int]] = {}
            for t in terms:
                term_positions[t] = [m.start() for m in re.finditer(re.escape(t), text_lower)]
            rarest = min(terms, key=lambda t: len(term_positions.get(t, [])))
            for pos in term_positions.get(rarest, []):
                if all(
                    any(abs(p - pos) < 200 for p in term_positions.get(t, []))
                    for t in terms if t != rarest
                ):
                    match_positions.append(pos)

    # 3. 单词项兜底
    if not match_positions:
        for t in query_lower.split():
            for m in re.finditer(re.escape(t), text_lower):
                match_positions.append(m.start())

    if not match_positions:
        return full_text[:max_chars] + ("\n\n...[后续对话已截断]..." if max_chars < len(full_text) else "")

    match_positions.sort()

    # 找覆盖最多命中点的窗口（bias：命中点前 25%，后 75%，对齐 Hermes）
    best_start, best_count = 0, 0
    for candidate in match_positions:
        ws = max(0, candidate - max_chars // 4)
        we = ws + max_chars
        if we > len(full_text):
            ws = max(0, len(full_text) - max_chars)
            we = len(full_text)
        count = sum(1 for p in match_positions if ws <= p < we)
        if count > best_count:
            best_count, best_start = count, ws

    start = best_start
    end = min(len(full_text), start + max_chars)
    prefix = "...[前段对话已截断]...\n\n" if start > 0 else ""
    suffix = "\n\n...[后续对话已截断]..." if end < len(full_text) else ""
    return prefix + full_text[start:end] + suffix


# ══════════════════════════════════════════════════════════════════════════════
# LLM 摘要（对齐 Hermes _summarize_session）
# ══════════════════════════════════════════════════════════════════════════════

def _summarize_session(
    conversation_text: str,
    query: str,
    session_meta: Dict[str, Any],
    provider,
) -> Optional[str]:
    """
    用 LLM 对单个会话生成聚焦摘要。
    对齐 Hermes _summarize_session，系统提示和用户提示保持一致风格。
    失败时返回 None（调用方降级使用原始预览）。
    """
    started = _format_timestamp(session_meta.get("started_at"))
    msg_count = session_meta.get("message_count", "?")

    system_prompt = (
        "你是一个对话回溯助手，负责帮用户回忆过去的对话内容。"
        "请对以下历史对话生成聚焦摘要，重点关注搜索主题。\n\n"
        "摘要需包含：\n"
        "1. 用户当时想做什么或询问了什么\n"
        "2. 采取了哪些操作，结果如何\n"
        "3. 得出的关键结论、解决方案或决定\n"
        "4. 涉及的具体数据、时间、金额、名称等重要细节\n"
        "5. 未解决的事项（如有）\n\n"
        "要求：简洁有据，保留具体细节，用过去时态客观描述，不超过 800 字。"
    )

    user_prompt = (
        f"搜索主题：{query}\n"
        f"对话时间：{started}（共 {msg_count} 条消息）\n\n"
        f"【对话记录】\n{conversation_text}\n\n"
        f"请聚焦于「{query}」，对上述对话进行摘要。"
    )

    try:
        reply, _ = provider.chat([
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ])
        if reply and len(reply.strip()) > 30:
            return reply.strip()
        return None
    except Exception as e:
        print(f"[SessionSearch] 摘要 LLM 失败: {e}")
        return None


# ══════════════════════════════════════════════════════════════════════════════
# 数据库层（MySQL 对应 Hermes SQLite session DB）
# ══════════════════════════════════════════════════════════════════════════════

def _search_conversations_fulltext(user_id: int, query: str, limit: int = 50) -> List[Dict]:
    """
    MySQL FULLTEXT 搜索 messages 表，返回匹配的 (conversation_id, score, snippet) 列表。
    对齐 Hermes db.search_messages()（FTS5 搜索）。

    MySQL FULLTEXT 支持：
      - 自然语言模式（默认）：按相关度排序
      - 布尔模式：支持 +term -term "exact phrase" term* 等语法
    """
    from app.extensions import db as sqldb

    # 自动选模式：含布尔操作符时用 BOOLEAN MODE，否则用自然语言模式
    _BOOL_MARKERS = ('+', '-', '"', '*', '(', ')')
    use_boolean = any(c in query for c in _BOOL_MARKERS)

    try:
        if use_boolean:
            sql = """
                SELECT
                    m.conversation_id,
                    COUNT(*) AS match_count,
                    MIN(m.created_at) AS first_match,
                    SUBSTRING(m.content, 1, 200) AS preview
                FROM messages m
                WHERE m.user_id = :user_id
                  AND MATCH(m.content) AGAINST(:query IN BOOLEAN MODE)
                GROUP BY m.conversation_id
                ORDER BY match_count DESC
                LIMIT :limit
            """
        else:
            sql = """
                SELECT
                    m.conversation_id,
                    COUNT(*) AS match_count,
                    MIN(m.created_at) AS first_match,
                    SUBSTRING(m.content, 1, 200) AS preview,
                    SUM(MATCH(m.content) AGAINST(:query IN NATURAL LANGUAGE MODE)) AS relevance
                FROM messages m
                WHERE m.user_id = :user_id
                  AND MATCH(m.content) AGAINST(:query IN NATURAL LANGUAGE MODE)
                GROUP BY m.conversation_id
                ORDER BY relevance DESC
                LIMIT :limit
            """

        from sqlalchemy import text
        rows = sqldb.session.execute(
            text(sql),
            {"user_id": user_id, "query": query, "limit": limit}
        ).fetchall()

        return [dict(r._mapping) for r in rows]

    except Exception as e:
        print(f"[SessionSearch] FULLTEXT 搜索失败，降级关键词匹配: {e}")
        return _search_conversations_fallback(user_id, query, limit)


def _search_conversations_fallback(user_id: int, query: str, limit: int = 50) -> List[Dict]:
    """
    FULLTEXT 不可用时的降级方案：LIKE 匹配。
    """
    from app.extensions import db as sqldb
    from sqlalchemy import text

    # 拆词，每个词独立 LIKE
    terms = query.split()[:5]  # 最多取5个词防止爆炸
    if not terms:
        return []

    conditions = " AND ".join([f"m.content LIKE :term{i}" for i in range(len(terms))])
    params = {"user_id": user_id, "limit": limit}
    for i, t in enumerate(terms):
        params[f"term{i}"] = f"%{t}%"

    sql = f"""
        SELECT
            m.conversation_id,
            COUNT(*) AS match_count,
            MIN(m.created_at) AS first_match,
            SUBSTRING(m.content, 1, 200) AS preview
        FROM messages m
        WHERE m.user_id = :user_id AND ({conditions})
        GROUP BY m.conversation_id
        ORDER BY match_count DESC
        LIMIT :limit
    """
    try:
        rows = sqldb.session.execute(text(sql), params).fetchall()
        return [dict(r._mapping) for r in rows]
    except Exception as e:
        print(f"[SessionSearch] 降级 LIKE 搜索也失败: {e}")
        return []


def _get_conversation_messages(conversation_id: int, user_id: int) -> List[Dict]:
    """加载指定会话的所有消息，按时间升序，对应 Hermes db.get_messages_as_conversation()。"""
    from app.models.user_info import Message
    msgs = (
        Message.query
        .filter_by(conversation_id=conversation_id, user_id=user_id)
        .order_by(Message.created_at.asc())
        .all()
    )
    return [{"role": m.role, "content": m.content, "created_at": m.created_at} for m in msgs]


def _get_conversation_meta(conversation_id: int, user_id: int) -> Dict:
    """获取会话元数据，对应 Hermes db.get_session()。"""
    from app.models.user_info import Conversation, Message
    conv = Conversation.query.filter_by(id=conversation_id, user_id=user_id).first()
    if not conv:
        return {}
    msg_count = Message.query.filter_by(conversation_id=conversation_id).count()
    return {
        "conversation_id": conversation_id,
        "title": conv.title,
        "started_at": conv.created_at,
        "last_active": conv.updated_at or conv.created_at,
        "message_count": msg_count,
    }


# ══════════════════════════════════════════════════════════════════════════════
# 最近会话列表（无 LLM，对齐 Hermes _list_recent_sessions）
# ══════════════════════════════════════════════════════════════════════════════

def _list_recent_sessions(user_id: int, current_conversation_id: int, limit: int) -> dict:
    """
    返回最近 N 个会话的元数据（无 LLM 调用）。
    当 query 为空时使用，对齐 Hermes _list_recent_sessions。
    """
    from app.models.user_info import Conversation, Message
    from sqlalchemy import func
    from app.extensions import db as sqldb

    try:
        # 按最后活跃时间降序取最近的会话
        convs = (
            Conversation.query
            .filter_by(user_id=user_id)
            .filter(Conversation.id != current_conversation_id)
            .order_by(Conversation.updated_at.desc().nullslast(), Conversation.created_at.desc())
            .limit(limit)
            .all()
        )

        results = []
        for conv in convs:
            msg_count = Message.query.filter_by(conversation_id=conv.id).count()
            # 取最后一条用户消息作为预览
            last_user_msg = (
                Message.query
                .filter_by(conversation_id=conv.id, role='user')
                .order_by(Message.created_at.desc())
                .first()
            )
            preview = ""
            if last_user_msg and last_user_msg.content:
                preview = last_user_msg.content[:100]
                if len(last_user_msg.content) > 100:
                    preview += "..."

            results.append({
                "conversation_id": conv.id,
                "title": conv.title or "未命名对话",
                "started_at": _format_timestamp(conv.created_at),
                "last_active": _format_timestamp(conv.updated_at or conv.created_at),
                "message_count": msg_count,
                "preview": preview,
            })

        return {
            "success": True,
            "mode": "recent",
            "results": results,
            "count": len(results),
            "message": f"显示最近 {len(results)} 个对话。输入关键词可搜索特定话题。",
        }
    except Exception as e:
        return {"success": False, "error": f"获取最近会话失败: {e}"}


# ══════════════════════════════════════════════════════════════════════════════
# 主函数：session_search（对齐 Hermes session_search()）
# ══════════════════════════════════════════════════════════════════════════════

def session_search(
    user_id: int,
    query: str,
    current_conversation_id: int,
    provider,
    limit: int = 3,
) -> dict:
    """
    搜索历史会话并返回聚焦摘要。

    对齐 Hermes session_search() 主流程：
      1. 无 query → 返回最近会话列表（无 LLM，零成本）
      2. 有 query → FULLTEXT 搜索 → 分组去重 → 并行 LLM 摘要 → 返回结构化结果

    参数：
        user_id:                  当前用户 ID
        query:                    搜索词（空 = 浏览最近会话模式）
        current_conversation_id:  当前会话 ID（搜索结果中排除）
        provider:                 ModelProvider 实例（用于摘要）
        limit:                    最多返回几个会话摘要（默认 3，上限 5）

    返回：dict（可直接 json.dumps 作为工具 observation）
    """
    limit = min(limit, 5)

    # ── 无 query：浏览最近会话（对齐 Hermes 空查询模式）──────────────
    if not query or not query.strip():
        return _list_recent_sessions(user_id, current_conversation_id, limit)

    query = query.strip()

    try:
        # Step 1: FULLTEXT 搜索，找匹配的会话（取 50 条候选，对齐 Hermes limit=50）
        raw_results = _search_conversations_fulltext(user_id, query, limit=50)

        if not raw_results:
            return {
                "success": True,
                "query": query,
                "results": [],
                "count": 0,
                "message": "未找到匹配的历史对话。",
            }

        # Step 2: 过滤当前会话，取前 N 个唯一会话（对齐 Hermes dedup + skip current）
        seen_conv_ids = []
        for r in raw_results:
            cid = r["conversation_id"]
            if cid == current_conversation_id:
                continue
            if cid not in seen_conv_ids:
                seen_conv_ids.append(cid)
            if len(seen_conv_ids) >= limit:
                break

        if not seen_conv_ids:
            return {
                "success": True,
                "query": query,
                "results": [],
                "count": 0,
                "message": "未找到除当前会话外的匹配历史对话。",
            }

        # Step 3: 加载会话消息 + 截断 + 准备摘要任务
        tasks = []
        for conv_id in seen_conv_ids:
            try:
                messages = _get_conversation_messages(conv_id, user_id)
                if not messages:
                    continue
                meta = _get_conversation_meta(conv_id, user_id)
                conv_text = _format_conversation(messages)
                conv_text = _truncate_around_matches(conv_text, query)
                tasks.append((conv_id, conv_text, meta))
            except Exception as e:
                print(f"[SessionSearch] 准备会话 {conv_id} 失败: {e}")

        if not tasks:
            return {
                "success": True,
                "query": query,
                "results": [],
                "count": 0,
                "message": "匹配的历史对话无法加载。",
            }

        # Step 4: 并行摘要（对齐 Hermes asyncio.gather，这里用 ThreadPoolExecutor）
        summaries = []
        summarize_results = {}

        def _do_summarize(conv_id, conv_text, meta):
            return conv_id, _summarize_session(conv_text, query, meta, provider)

        with ThreadPoolExecutor(max_workers=min(len(tasks), 3)) as executor:
            future_map = {
                executor.submit(_do_summarize, cid, txt, meta): cid
                for cid, txt, meta in tasks
            }
            try:
                for future in as_completed(future_map, timeout=SUMMARIZE_TIMEOUT):
                    conv_id, summary = future.result()
                    summarize_results[conv_id] = summary
            except FuturesTimeoutError:
                print(f"[SessionSearch] 摘要超时（{SUMMARIZE_TIMEOUT}s）")

        # Step 5: 组装结果（对齐 Hermes 输出结构）
        for conv_id, conv_text, meta in tasks:
            summary = summarize_results.get(conv_id)

            entry = {
                "conversation_id": conv_id,
                "title": meta.get("title", "未命名对话"),
                "when": _format_timestamp(meta.get("started_at")),
                "message_count": meta.get("message_count", 0),
            }

            if summary:
                entry["summary"] = summary
            else:
                # 降级：截取前 500 字作为原始预览（对齐 Hermes fallback preview）
                preview = conv_text[:500] + "\n…[截断]" if len(conv_text) > 500 else conv_text
                entry["summary"] = f"[原始预览 — 摘要不可用]\n{preview}"

            summaries.append(entry)

        return {
            "success": True,
            "query": query,
            "results": summaries,
            "count": len(summaries),
            "sessions_searched": len(seen_conv_ids),
        }

    except Exception as e:
        import traceback
        traceback.print_exc()
        return {"success": False, "error": f"历史搜索失败: {str(e)}"}
