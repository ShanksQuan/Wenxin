from flask import Blueprint, request, jsonify, Response, stream_with_context
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.extensions import db
from app.models.user_info import Conversation, UserInfo, beijing_time, Message
from datetime import timedelta
from app.models.mongodb import mongo_manager
import json

conversation_bp = Blueprint('conversation', __name__)


@conversation_bp.route('', methods=['POST'])
@jwt_required()
def create_conversation():
    """创建新对话，使用第一句话作为标题"""
    user_id = int(get_jwt_identity())
    data = request.get_json()

    first_message = data.get('first_message', '')
    assistant_id = data.get('assistant_id')  # 可选：指定助手
    title = first_message[:50] if first_message else '新对话'

    conversation = Conversation(user_id=user_id, title=title, assistant_id=assistant_id)
    db.session.add(conversation)
    db.session.commit()

    if first_message:
        user_msg = Message(
            conversation_id=conversation.id,
            user_id=user_id,
            role='user',
            content=first_message
        )
        db.session.add(user_msg)

        from app.utils.ai_process import generate_enhanced_ai_response
        reply_text, _, _files = generate_enhanced_ai_response(
            first_message, user_id,
            conversation_id=conversation.id,
            assistant_id=assistant_id,
        )

        assistant_msg = Message(
            conversation_id=conversation.id,
            user_id=user_id,
            role='assistant',
            content=reply_text
        )
        db.session.add(assistant_msg)
        db.session.commit()

    return jsonify({
        'conversation_id': conversation.id,
        'title': conversation.title,
        'created_at': conversation.created_at.isoformat()
    }), 201


@conversation_bp.route('', methods=['GET'])
@jwt_required()
def list_conversations():
    """获取用户的对话列表（支持按时间范围筛选：7天/30天；支持 ?q= 关键词搜索）"""
    user_id = int(get_jwt_identity())
    date_range = request.args.get('date_range')
    search_q = request.args.get('q', '').strip()

    query = Conversation.query.filter_by(user_id=user_id).order_by(Conversation.updated_at.desc())

    if date_range:
        now = beijing_time()
        if date_range == '7days':
            query = query.filter(Conversation.created_at >= now - timedelta(days=7))
        elif date_range == '30days':
            query = query.filter(Conversation.created_at >= now - timedelta(days=30))
        else:
            return jsonify({'error': '时间范围参数无效，支持7days或30days'}), 400

    if search_q:
        from sqlalchemy import or_
        # 匹配标题，或消息内容含关键词的对话
        msg_conv_ids = db.session.query(Message.conversation_id).filter(
            Message.user_id == user_id,
            Message.content.like(f'%{search_q}%'),
        ).distinct().subquery()
        query = query.filter(
            or_(
                Conversation.title.like(f'%{search_q}%'),
                Conversation.id.in_(msg_conv_ids),
            )
        )

    conversations = query.all()
    return jsonify([{
        'id': conv.id,
        'title': conv.title,
        'created_at': conv.created_at.isoformat(),
        'updated_at': conv.updated_at.isoformat() if conv.updated_at else None,
        'info_count': conv.info_items.count(),
        'unread_count': _unread_count(conv),
    } for conv in conversations]), 200


@conversation_bp.route('/<int:conv_id>', methods=['GET'])
@jwt_required()
def get_conversation(conv_id):
    """获取单个对话详情（包含该对话下的所有信息项）"""
    user_id = int(get_jwt_identity())
    conversation = Conversation.query.filter_by(id=conv_id, user_id=user_id).first()
    if not conversation:
        return jsonify({'error': '对话不存在'}), 404

    messages = conversation.messages.order_by(Message.created_at.asc()).all()
    info_items = conversation.info_items.order_by(UserInfo.created_at.asc()).all()

    # 自动更新已读：将最新一条消息标记为已读
    if messages:
        last_msg_id = messages[-1].id
        if conversation.last_read_message_id != last_msg_id:
            conversation.last_read_message_id = last_msg_id
            db.session.commit()

    return jsonify({
        'id': conversation.id,
        'title': conversation.title,
        'created_at': conversation.created_at.isoformat(),
        'updated_at': conversation.updated_at.isoformat() if conversation.updated_at else None,
        'messages': [{
            'id': msg.id,
            'role': msg.role,
            'content': msg.content,
            'created_at': msg.created_at.isoformat(),
            'reactions': _serialize_reactions(msg, user_id),
        } for msg in messages],
        'info_items': [{
            'id': item.id,
            'info_type': item.info_type,
            'title': item.title,
            'description': item.description,
            'content': item.content,
            'created_at': item.created_at.isoformat()
        } for item in info_items]
    }), 200


@conversation_bp.route('/<int:conv_id>/message', methods=['POST'])
@jwt_required()
def send_message(conv_id):
    """
    发送消息并获取智能体回复。

    ReAct 闭环流程：
    1. 保存用户消息
    2. 调用 generate_enhanced_ai_response（含 Function Calling）
    3. 如有 tool_results，将 add_weekly_task 等结果持久化到 SQL
    4. 保存 AI 最终回复
    """
    user_id = int(get_jwt_identity())
    data = request.get_json()

    conversation = Conversation.query.filter_by(id=conv_id, user_id=user_id).first()
    if not conversation:
        return jsonify({'error': '对话不存在'}), 404

    user_message = data.get('content')
    if not user_message:
        return jsonify({'error': '消息内容不能为空'}), 400

    assistant_id = conversation.assistant_id  # 从对话继承助手配置

    # 1. 保存用户消息
    user_msg = Message(
        conversation_id=conv_id,
        user_id=user_id,
        role='user',
        content=user_message
    )
    db.session.add(user_msg)

    # 2. 获取历史对话上下文
    from app.utils.ai_process import truncate_context, generate_enhanced_ai_response
    history_messages = conversation.messages.order_by(Message.created_at.asc()).limit(20).all()
    context = [
        {'role': msg.role, 'content': msg.content}
        for msg in history_messages
    ]
    context = truncate_context(context, max_tokens=1000)

    # 限制用户输入长度
    if len(user_message) > 150:
        user_message = user_message[:150] + "..."

    # 3. 统一走 ReAct 闭环
    # 如果用户发出明确保存指令，将最近对话内容注入消息，让 AI 通过 sync_knowledge 工具提取并保存
    user_intent = user_message.strip()
    if user_intent in ['保存', '是', '需要保存']:
        recent_content = "\n".join([f"{msg['role']}: {msg['content']}" for msg in context[-5:]])
        enriched_message = f"[保存指令] 请将以下最近对话中有价值的信息提取并保存：\n{recent_content}"
        reply_text, tool_results, _files = generate_enhanced_ai_response(enriched_message, user_id, context=None, conversation_id=conv_id, assistant_id=assistant_id)
    else:
        reply_text, tool_results, _files = generate_enhanced_ai_response(user_message, user_id, context=context, conversation_id=conv_id, assistant_id=assistant_id)

    assistant_reply = reply_text
    for tr in tool_results:
        _handle_tool_result_side_effects(user_id, conv_id, tr)

    # 4. 保存 AI 回复
    assistant_msg = Message(
        conversation_id=conv_id,
        user_id=user_id,
        role='assistant',
        content=assistant_reply
    )
    db.session.add(assistant_msg)

    # 7. 更新对话时间
    conversation.updated_at = beijing_time()
    db.session.commit()

    return jsonify({
        'user_message': {
            'id': user_msg.id,
            'content': user_msg.content,
            'created_at': user_msg.created_at.isoformat()
        },
        'assistant_reply': {
            'id': assistant_msg.id,
            'content': assistant_msg.content,
            'created_at': assistant_msg.created_at.isoformat()
        }
    }), 201


@conversation_bp.route('/<int:conv_id>/message/<int:msg_id>/reaction', methods=['POST'])
@jwt_required()
def toggle_reaction(conv_id, msg_id):
    """
    切换表情反应：已存在则删除（取消），不存在则添加。
    请求体：{"emoji": "👍"}
    响应：{"action": "added"|"removed", "emoji": "...", "reactions": [...]}
    """
    user_id = int(get_jwt_identity())
    data = request.get_json() or {}
    emoji = data.get('emoji', '').strip()
    if not emoji:
        return jsonify({'error': '缺少 emoji 字段'}), 400

    conversation = Conversation.query.filter_by(id=conv_id, user_id=user_id).first()
    if not conversation:
        return jsonify({'error': '对话不存在'}), 404

    msg = Message.query.filter_by(id=msg_id, conversation_id=conv_id).first()
    if not msg:
        return jsonify({'error': '消息不存在'}), 404

    from app.models.user_info import MessageReaction
    existing = MessageReaction.query.filter_by(
        message_id=msg_id, user_id=user_id, emoji=emoji
    ).first()

    if existing:
        db.session.delete(existing)
        action = 'removed'
    else:
        reaction = MessageReaction(message_id=msg_id, user_id=user_id, emoji=emoji)
        db.session.add(reaction)
        action = 'added'

    db.session.commit()
    return jsonify({
        'action': action,
        'emoji': emoji,
        'reactions': _serialize_reactions(msg, user_id),
    }), 200


@conversation_bp.route('/<int:conv_id>/message/<int:msg_id>/reactions', methods=['GET'])
@jwt_required()
def get_reactions(conv_id, msg_id):
    """获取某条消息的所有表情反应（含当前用户是否已反应）"""
    user_id = int(get_jwt_identity())

    conversation = Conversation.query.filter_by(id=conv_id, user_id=user_id).first()
    if not conversation:
        return jsonify({'error': '对话不存在'}), 404

    msg = Message.query.filter_by(id=msg_id, conversation_id=conv_id).first()
    if not msg:
        return jsonify({'error': '消息不存在'}), 404

    return jsonify({'reactions': _serialize_reactions(msg, user_id)}), 200


@conversation_bp.route('/<int:conv_id>/read', methods=['PUT'])
@jwt_required()
def mark_conversation_read(conv_id):
    """将对话中所有消息标记为已读"""
    user_id = int(get_jwt_identity())
    conversation = Conversation.query.filter_by(id=conv_id, user_id=user_id).first()
    if not conversation:
        return jsonify({'error': '对话不存在'}), 404

    last_msg = conversation.messages.order_by(Message.id.desc()).first()
    if last_msg:
        conversation.last_read_message_id = last_msg.id
        db.session.commit()

    return jsonify({'unread_count': 0}), 200


@conversation_bp.route('/<int:conv_id>/message/stream', methods=['POST'])
@jwt_required()
def send_message_stream(conv_id):
    """
    流式 SSE 回复端点。

    SSE 事件序列：
      data: {"event": "typing", "user_msg_id": <id>}       ← 立即发出，前端可展示"思考中"
      data: {"event": "chunk",  "text": "<片段>"}           ← 分批推送 AI 回复文本
      data: {"event": "done",   "assistant_msg_id": <id>}  ← 回复完成
      data: {"event": "error",  "message": "<原因>"}        ← 异常时
    """
    user_id = int(get_jwt_identity())
    data = request.get_json()

    conversation = Conversation.query.filter_by(id=conv_id, user_id=user_id).first()
    if not conversation:
        return jsonify({'error': '对话不存在'}), 404

    user_message = data.get('content', '').strip()
    if not user_message:
        return jsonify({'error': '消息内容不能为空'}), 400

    assistant_id = conversation.assistant_id

    # 保存用户消息（在流开始前持久化，避免生成器内部出错时丢失）
    user_msg = Message(
        conversation_id=conv_id,
        user_id=user_id,
        role='user',
        content=user_message,
    )
    db.session.add(user_msg)
    db.session.commit()

    # 准备历史上下文（在请求线程内读取，避免生成器内延迟查询）
    from app.utils.ai_process import truncate_context, generate_enhanced_ai_response
    history_messages = conversation.messages.order_by(Message.created_at.asc()).limit(20).all()
    context = [{'role': msg.role, 'content': msg.content} for msg in history_messages]
    context = truncate_context(context, max_tokens=1000)

    if len(user_message) > 150:
        user_message = user_message[:150] + '...'

    user_intent = user_message.strip()
    if user_intent in ['保存', '是', '需要保存']:
        recent_content = '\n'.join([f"{m['role']}: {m['content']}" for m in context[-5:]])
        ai_input = f'[保存指令] 请将以下最近对话中有价值的信息提取并保存：\n{recent_content}'
        ai_context = None
    else:
        ai_input = user_message
        ai_context = context

    def generate():
        # 立即推送 typing 事件，前端可展示"思考中"动画
        yield f'data: {json.dumps({"event": "typing", "user_msg_id": user_msg.id}, ensure_ascii=False)}\n\n'

        try:
            reply_text, tool_results, _files = generate_enhanced_ai_response(
                ai_input, user_id,
                context=ai_context,
                conversation_id=conv_id,
                assistant_id=assistant_id,
            )

            # 处理工具副作用
            for tr in tool_results:
                _handle_tool_result_side_effects(user_id, conv_id, tr)

            # 保存 AI 回复
            assistant_msg = Message(
                conversation_id=conv_id,
                user_id=user_id,
                role='assistant',
                content=reply_text,
            )
            db.session.add(assistant_msg)
            conversation.updated_at = beijing_time()
            # 自动标记已读（用户正在看这个对话）
            conversation.last_read_message_id = assistant_msg.id if assistant_msg.id else None
            db.session.commit()

            # 分块推送回复文本（每次 6 个字符，给前端打字效果）
            chunk_size = 6
            for i in range(0, len(reply_text), chunk_size):
                chunk = reply_text[i:i + chunk_size]
                yield f'data: {json.dumps({"event": "chunk", "text": chunk}, ensure_ascii=False)}\n\n'

            yield f'data: {json.dumps({"event": "done", "assistant_msg_id": assistant_msg.id}, ensure_ascii=False)}\n\n'

        except Exception as e:
            import traceback
            traceback.print_exc()
            yield f'data: {json.dumps({"event": "error", "message": str(e)}, ensure_ascii=False)}\n\n'

    return Response(
        stream_with_context(generate()),
        mimetype='text/event-stream',
        headers={
            'Cache-Control': 'no-cache',
            'X-Accel-Buffering': 'no',
            'Connection': 'keep-alive',
        },
    )


@conversation_bp.route('/<int:conv_id>', methods=['DELETE'])
@jwt_required()
def delete_conversation(conv_id):
    """删除指定对话及相关的所有消息和信息项"""
    user_id = int(get_jwt_identity())

    conversation = Conversation.query.filter_by(id=conv_id, user_id=user_id).first()
    if not conversation:
        return jsonify({'error': '对话不存在或无权删除'}), 404

    try:
        db.session.delete(conversation)
        db.session.commit()
        return jsonify({'message': '对话删除成功'}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': f'删除对话失败: {str(e)}'}), 500


@conversation_bp.route('/info_by_category', methods=['GET'])
@jwt_required()
def get_info_by_category():
    """根据分类获取用户信息"""
    user_id = int(get_jwt_identity())
    category = request.args.get('category')

    if not category:
        return jsonify({'error': '缺少category参数'}), 400

    infos = UserInfo.query.filter_by(user_id=user_id, category=category).order_by(
        UserInfo.created_at.desc()
    ).all()

    return jsonify([{
        'id': info.id,
        'info_type': info.info_type,
        'title': info.title,
        'description': info.description,
        'category': info.category,
        'content': info.content,
        'created_at': info.created_at.isoformat(),
        'due_time': info.due_time.isoformat() if info.due_time else None,
        'amount': info.amount
    } for info in infos]), 200


# ============================================================
# 辅助函数
# ============================================================

def _serialize_reactions(msg, user_id: int) -> list:
    """
    将消息的表情反应序列化为前端友好格式。
    返回：[{"emoji": "👍", "count": 2, "reacted": True}, ...]
    按数量倒序排列。
    """
    from collections import Counter
    all_reactions = msg.reactions.all()
    counts = Counter(r.emoji for r in all_reactions)
    user_emojis = {r.emoji for r in all_reactions if r.user_id == user_id}
    return sorted(
        [{'emoji': emoji, 'count': count, 'reacted': emoji in user_emojis}
         for emoji, count in counts.items()],
        key=lambda x: -x['count'],
    )


def _unread_count(conversation):
    """计算对话中未读的助手消息数量"""
    if conversation.last_read_message_id is None:
        return conversation.messages.filter_by(role='assistant').count()
    return conversation.messages.filter(
        Message.id > conversation.last_read_message_id,
        Message.role == 'assistant',
    ).count()


def _parse_due_time(description_text):
    """从描述文本中解析 due_time（不再调用 extract_time_reference）"""
    from datetime import datetime
    import re
    # 简单匹配 YYYY-MM-DD HH:MM 格式，AI 在生成描述时应已包含具体日期
    patterns = [
        (r'\d{4}-\d{2}-\d{2} \d{2}:\d{2}', '%Y-%m-%d %H:%M'),
        (r'\d{4}-\d{2}-\d{2}', '%Y-%m-%d'),
    ]
    for pattern, fmt in patterns:
        match = re.search(pattern, description_text)
        if match:
            try:
                return datetime.strptime(match.group(), fmt)
            except ValueError:
                continue
    return None


def _save_to_knowledge_base(user_id, info_items):
    """保存信息到 MongoDB 知识库（MongoDB 不可用时静默失败）"""
    for item in info_items:
        try:
            knowledge_item = {
                'content': item.get('content', item.get('description', '')),
                'title': item.get('title', '未命名'),
                'category': item.get('category', 'general'),
                'source': item.get('source', 'user_upload')
            }
            mongo_manager.store_knowledge_item(user_id, knowledge_item)
        except Exception as e:
            print(f"知识库写入失败（静默降级）: {e}")


def _handle_tool_result_side_effects(user_id, conv_id, tool_result):
    """
    处理工具结果的持久化副作用：
    - sync_knowledge：将提取的信息项同时写入 UserInfo SQL（供对话详情展示）
    - store_to_long_term_memory 降级到 SQL 时：补充 conversation_id
    """
    tool_name = tool_result.get('tool_name')
    result = tool_result.get('result', {})
    args = tool_result.get('arguments', {})

    if tool_name == 'sync_knowledge' and result.get('success'):
        # sync_knowledge 由 AI 调用时（尤其是"保存指令"场景），
        # 将提取的信息项写入 UserInfo SQL，绑定到当前对话
        items = args.get('items', [])
        for item in items:
            try:
                due_time = _parse_due_time(item.get('description', ''))
                valid_categories = ['temporary', 'meeting', 'work', 'finance']
                category = item.get('category', 'temporary')
                if category not in valid_categories:
                    category = 'temporary'
                user_info = UserInfo(
                    user_id=user_id,
                    conversation_id=conv_id,
                    info_type='text',
                    content=item.get('description', ''),
                    category=category,
                    title=item.get('title', '未命名'),
                    description=item.get('description', ''),
                    due_time=due_time
                )
                db.session.add(user_info)
            except Exception as e:
                print(f"sync_knowledge 写入 UserInfo 失败: {e}")

    elif tool_name == 'store_to_long_term_memory' and result.get('stored_to') == 'sql_fallback':
        # 降级存储时补充 conversation_id
        try:
            latest = UserInfo.query.filter_by(
                user_id=user_id,
                title=args.get('title', '')
            ).order_by(UserInfo.created_at.desc()).first()
            if latest and not latest.conversation_id:
                latest.conversation_id = conv_id
                db.session.flush()
        except Exception as e:
            print(f"补充 conversation_id 失败: {e}")
