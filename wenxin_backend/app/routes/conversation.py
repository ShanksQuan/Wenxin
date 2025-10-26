from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.extensions import db
from app.models.user_info import Conversation, UserInfo, beijing_time, Message
from datetime import timedelta
from app.models.mongodb import mongo_manager
from app.utils.time_utils import get_current_time_str

conversation_bp = Blueprint('conversation', __name__)

@conversation_bp.route('', methods=['POST'])
@jwt_required()
def create_conversation():
    """创建新对话，使用第一句话作为标题"""
    user_id = int(get_jwt_identity())
    data = request.get_json()
    
    # 获取第一条消息内容（如果有）
    first_message = data.get('first_message', '')
    
    # 使用第一句话作为对话标题（最多50字符）
    title = first_message[:50] if first_message else '新对话'
    
    # 创建对话
    conversation = Conversation(
        user_id=user_id,
        title=title
    )
    db.session.add(conversation)
    db.session.commit()
    
    # 如果有第一条消息，保存并生成回复
    if first_message:
        # 保存用户消息
        user_msg = Message(
            conversation_id=conversation.id,
            user_id=user_id,
            role='user',
            content=first_message
        )
        db.session.add(user_msg)
        
        # 使用增强的AI响应生成函数
        assistant_reply = generate_enhanced_ai_response(first_message, user_id)
        
        # 保存回复
        assistant_msg = Message(
            conversation_id=conversation.id,
            user_id=user_id,
            role='assistant',
            content=assistant_reply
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
    """获取用户的对话列表（支持按时间范围筛选：7天/30天）"""
    user_id = int(get_jwt_identity())
    date_range = request.args.get('date_range')  # 可选参数：7days/30days
    
    # 基础查询：用户的所有对话，按更新时间倒序（最新的在前面）
    query = Conversation.query.filter_by(user_id=user_id).order_by(Conversation.updated_at.desc())
    
    # 时间范围筛选
    if date_range:
        now = beijing_time()
        if date_range == '7days':
            query = query.filter(Conversation.created_at >= now - timedelta(days=7))
        elif date_range == '30days':
            query = query.filter(Conversation.created_at >= now - timedelta(days=30))
        else:
            return jsonify({'error': '时间范围参数无效，支持7days或30days'}), 400
    
    conversations = query.all()
    return jsonify([{
        'id': conv.id,
        'title': conv.title,
        'created_at': conv.created_at.isoformat(),
        'updated_at': conv.updated_at.isoformat() if conv.updated_at else None,
        'info_count': conv.info_items.count()  # 该对话包含的信息项数量
    } for conv in conversations]), 200

@conversation_bp.route('/<int:conv_id>', methods=['GET'])
@jwt_required()
def get_conversation(conv_id):
    """获取单个对话详情（包含该对话下的所有信息项）"""
    user_id = int(get_jwt_identity())
    conversation = Conversation.query.filter_by(id=conv_id, user_id=user_id).first()
    if not conversation:
        return jsonify({'error': '对话不存在'}), 404
    
    # 获取消息记录（按时间正序）
    messages = conversation.messages.order_by(Message.created_at.asc()).all()
    # 获取该对话下的所有信息项（按时间正序排列，模拟对话流）
    info_items = conversation.info_items.order_by(UserInfo.created_at.asc()).all()
    return jsonify({
        'id': conversation.id,
        'title': conversation.title,
        'created_at': conversation.created_at.isoformat(),
        'updated_at': conversation.updated_at.isoformat() if conversation.updated_at else None,
        'messages': [{
            'id': msg.id,
            'role': msg.role,
            'content': msg.content,
            'created_at': msg.created_at.isoformat()
        } for msg in messages],
        'info_items': [{
            'id': item.id,
            'info_type': item.info_type,
            'title': item.title,
            'description': item.description,
            'content': item.content,  # 文本内容或图片路径
            'created_at': item.created_at.isoformat()
        } for item in info_items]
    }), 200



import dashscope
from flask import current_app
from app.utils.ai_process import detect_savable_info,process_text_with_ai,truncate_context, generate_enhanced_ai_response
from app.models.mongodb import mongo_manager
from app.utils.time_utils import get_current_weekday, get_current_time_str, extract_time_reference

@conversation_bp.route('/<int:conv_id>/message', methods=['POST'])
@jwt_required()
def send_message(conv_id):
    """发送消息并获取智能体回复（类似大模型对话）"""
    user_id = int(get_jwt_identity())
    data = request.get_json()
    
    # 验证对话存在且属于用户
    conversation = Conversation.query.filter_by(id=conv_id, user_id=user_id).first()
    if not conversation:
        return jsonify({'error': '对话不存在'}), 404
    
    # 验证消息内容
    user_message = data.get('content')
    if not user_message:
        return jsonify({'error': '消息内容不能为空'}), 400
    
    # 1. 保存用户消息
    user_msg = Message(
        conversation_id=conv_id,
        user_id=user_id,
        role='user',
        content=user_message
    )
    db.session.add(user_msg)
    
    # 2. 获取历史对话上下文
    history_messages = conversation.messages.order_by(Message.created_at.asc()).limit(20).all()
    context = [
        {'role': msg.role, 'content': msg.content} 
        for msg in history_messages
    ]
    # 截断上下文
    context = truncate_context(context, max_tokens=1000)

    # 限制用户输入长度
    if len(user_message) > 150:
      user_message = user_message[:150] + "..."

    # 检测用户是否发送保存指令
    user_intent = user_message.strip().lower()
    if user_intent in ['保存', '是', '需要保存']:
       # 提取最近对话内容生成待保存文本
       recent_content = "\n".join([f"{msg['role']}: {msg['content']}" for msg in context[-5:]])
       # 调用现有文本处理函数生成信息项
       extracted_items = process_text_with_ai(recent_content)
    
       # 保存到UserInfo和MongoDB知识库
       for item in extracted_items:
            # 提取信息描述中的时间参考
            description_text = item['description']
            due_time_str = extract_time_reference(description_text)
            due_time = None
            
            # 如果解析到时间，转换为datetime对象
            if due_time_str:
                try:
                    if ' ' in due_time_str:  # 包含时间
                        due_time = datetime.strptime(due_time_str, '%Y-%m-%d %H:%M')
                    else:  # 只有日期
                        due_time = datetime.strptime(due_time_str, '%Y-%m-%d')
                except ValueError:
                    due_time = None
            
            # 保存到SQL数据库
            user_info = UserInfo(
                user_id=user_id,
                conversation_id=conv_id,
                info_type='text',
                content=recent_content,
                category=item['category'],
                title=item['title'],
                description=item['description'],
                due_time=due_time
            )
            db.session.add(user_info)
            
       # 在循环外调用统一的保存函数
       # 为save_to_knowledge_base准备数据格式
       for item in extracted_items:
           item['content'] = recent_content
           item['source'] = 'user_conversation'
       save_to_knowledge_base(user_id, extracted_items)
       
       db.session.commit()
       
       # 生成确认回复
       assistant_reply = "已为你保存相关信息,可在对话详情中查看。"
    else:
        # 3. 使用增强的AI响应生成回复
        assistant_reply = generate_enhanced_ai_response(user_message, user_id)
    
    # 4. 保存智能体回复
    assistant_msg = Message(
        conversation_id=conv_id,
        user_id=user_id,
        role='assistant',
        content=assistant_reply
    )
    db.session.add(assistant_msg)
    
    # 5. 更新对话最后更新时间
    conversation.updated_at = beijing_time()
    db.session.commit()
    
    # 6. 返回结果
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


@conversation_bp.route('/<int:conv_id>', methods=['DELETE'])
@jwt_required()
def delete_conversation(conv_id):
    """删除指定对话及相关的所有消息和信息项"""
    user_id = int(get_jwt_identity())
    
    # 验证对话存在且属于当前用户
    conversation = Conversation.query.filter_by(id=conv_id, user_id=user_id).first()
    if not conversation:
        return jsonify({'error': '对话不存在或无权删除'}), 404
    
    try:
        # 删除对话（通过级联关系会自动删除相关的Message和UserInfo）
        db.session.delete(conversation)
        db.session.commit()
        
        return jsonify({'message': '对话删除成功'}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': f'删除对话失败: {str(e)}'}), 500