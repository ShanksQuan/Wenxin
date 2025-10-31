import os
import uuid
from datetime import datetime
from flask import Blueprint, request, jsonify, current_app
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.extensions import db
from app.models.user_info import UserInfo, Conversation, beijing_time
from app.utils.ai_process import process_text_with_ai, process_image_with_ai, generate_enhanced_ai_response
from app.models.mongodb import mongo_manager
from app.utils.time_utils import extract_time_reference, is_vague_time_reference

process_bp = Blueprint('process', __name__)


#新增save_to_knowledge_base函数
def save_to_knowledge_base(user_id, info_items):
    """保存信息到用户知识库"""
    for item in info_items:
        knowledge_item = {
            'content': item.get('content', ''),
            'title': item.get('title', '未命名'),
            'category': item.get('category', 'general'),
            'source': 'user_upload'
        }
        # 处理时间信息
        if 'content' in item:
            time_reference = extract_time_reference(item['content'])
            if time_reference:
                knowledge_item['metadata'] = {
                    'time_reference': time_reference
                }
        
        # 保存到MongoDB知识库
        mongo_manager.store_knowledge_item(user_id, knowledge_item)

# 允许的文件扩展名
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'txt'}

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

@process_bp.route('/upload', methods=['POST'])
@jwt_required()
def upload_info():
    """上传信息并进行分类处理"""
    user_id = int(get_jwt_identity())
    
    # 获取对话ID（必传参数）
    conversation_id = request.form.get('conversation_id')
    if not conversation_id:
        return jsonify({'error': '缺少conversation_id参数（必须指定对话）'}), 400
    try:
        conversation_id = int(conversation_id)
    except ValueError:
        return jsonify({'error': 'conversation_id必须是整数'}), 400
    
    # 验证对话是否属于当前用户
    conversation = Conversation.query.filter_by(id=conversation_id, user_id=user_id).first()
    if not conversation:
        return jsonify({'error': '对话不存在或无权访问'}), 404
    # 判断是否为首次上传
    is_first_upload = not UserInfo.query.filter_by(conversation_id=conversation_id).first()
    # 检查是否有文件或文本内容
    if 'file' not in request.files and 'text' not in request.form:
        return jsonify({'error': '没有提供文件或文本内容'}), 400
    
    info_items = []
    user_infos = []  # 存储待提交的用户信息对象
    
    # 处理文件上传
    if 'file' in request.files:
        file = request.files['file']
        if file and allowed_file(file.filename):
            info_type = 'image' if file.filename.rsplit('.', 1)[1].lower() in ['png', 'jpg', 'jpeg'] else 'other'
            
            # 保存文件
            filename = str(uuid.uuid4()) + '.' + file.filename.rsplit('.', 1)[1].lower()
            file_path = os.path.join(current_app.config.get('UPLOAD_FOLDER', 'uploads'), filename)
            
            # 确保上传目录存在
            os.makedirs(os.path.dirname(file_path) if os.path.dirname(file_path) else '.', exist_ok=True)
            file.save(file_path)
            current_app.extensions['user_2_ase_client'][user_id].send_image('image-test', file_path, user_id)    
            info_items = current_app.extensions['user_2_ase_queue'][user_id].get(timeout=10)
            # 使用AI处理图片并提取多个信息项
            # try:
            #     extracted_items = process_image_with_ai(file_path)
                
            #     # 为每个提取的信息项创建数据库记录（仅保留这一个循环）
            #     for item in extracted_items:
            #         user_info = UserInfo(
            #             user_id=user_id,
            #             conversation_id=conversation_id,
            #             info_type=info_type,
            #             content=file_path,
            #             category=item['category'],
            #             title=item['title'],
            #             description=item['description']
            #         )
            #         db.session.add(user_info)
            #         user_infos.append(user_info)
            #         info_items.append({
            #             'title': item['title'],
            #             'category': item['category']
            #         })
            #     # 保存到知识库
            #     save_to_knowledge_base(user_id, info_items)    
            # except Exception as e:
            #     # 如果AI处理失败，创建一个默认记录
            #     print(f"AI处理图片时出错: {e}")
            #     user_info = UserInfo(
            #         user_id=user_id,
            #         conversation_id=conversation_id,
            #         info_type=info_type,
            #         content=file_path,
            #         category='temporary',
            #         title='图片文件',
            #         description='上传的图片文件'
            #     )
            #     db.session.add(user_info)
            #     user_infos.append(user_info)
            #     info_items.append({
            #         'title': '图片文件',
            #         'category': 'temporary'
            #     })
        else:
            return jsonify({'error': '文件类型不支持'}), 400
    
    # 处理文本内容
    elif 'text' in request.form:
        info_type = 'text'
        content = request.form['text']
        
        # 使用AI处理文本并提取多个信息项
        try:
            extracted_items = process_text_with_ai(content)
            
            # 为每个提取的信息项创建数据库记录（仅保留这一个循环）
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
                
                # 检查是否包含模糊时间参考
                vague_time = is_vague_time_reference(description_text)
                
                # 创建用户信息记录
                user_info = UserInfo(
                    user_id=user_id,
                    conversation_id=conversation_id,
                    info_type=info_type,
                    content=content,
                    category=item['category'],
                    title=item['title'],
                    description=item['description'],
                    due_time=due_time
                )
                db.session.add(user_info)
                user_infos.append(user_info)
                
                # 构建返回的信息项
                info_item_data = {
                    'title': item['title'],
                    'category': item['category']
                }
                
                # 如果解析到时间，添加到返回数据
                if due_time:
                    info_item_data['due_time'] = due_time.isoformat()
                    
                # 如果有模糊时间需要追问，标记需要追问
                if vague_time and not due_time:
                    info_item_data['needs_time_clarification'] = True
                
                info_items.append(info_item_data)
                
            # 统一保存到知识库
            save_to_knowledge_base(user_id, info_items)
            
            # 检查是否需要时间追问
            needs_clarification = any(item.get('needs_time_clarification', False) for item in info_items)
            if needs_clarification:
                # 生成追问回复
                clarification_prompt = "我注意到您提到了一些时间信息，但需要更具体的日期。请问您说的具体是哪一天呢？"
                assistant_reply = generate_enhanced_ai_response(clarification_prompt, user_id)
                
                # 从app导入Message模型
                from app.models.user_info import Message
                
                # 保存追问消息
                clarification_message = Message(
                    conversation_id=conversation_id,
                    user_id=user_id,
                    role='assistant',
                    content=assistant_reply
                )
                db.session.add(clarification_message)
        except Exception as e:
            # 如果AI处理失败，创建一个默认记录
            print(f"AI处理文本时出错: {e}")
            user_info = UserInfo(
                user_id=user_id,
                conversation_id=conversation_id,
                info_type=info_type,
                content=content,
                category='temporary',
                title='文本内容',
                description=content
            )
            db.session.add(user_info)
            user_infos.append(user_info)
            info_items.append({
                'title': '文本内容',
                'category': 'temporary'
            })
    
    # 首次上传时，用第一个信息项的标题更新对话标题
    if is_first_upload and info_items:
        conversation.title = info_items[0]['title'][:50]  # 限制标题长度
    db.session.commit()
    
    # 提交后更新返回信息中的ID
    for i, user_info in enumerate(user_infos):
        info_items[i]['id'] = user_info.id
    
    return jsonify({
        'message': '信息上传并分类成功',
        'info_items': info_items
    }), 201


@process_bp.route('/info', methods=['GET'])
@jwt_required()
def list_info():
    """列出用户的所有信息，支持分类筛选"""
    user_id = int(get_jwt_identity())
    
    # 获取查询参数
    category = request.args.get('category')
    
    # 构建查询
    query = UserInfo.query.filter_by(user_id=user_id)
    if category:
        query = query.filter_by(category=category)
    
    infos = query.order_by(UserInfo.created_at.desc()).all()
    
    return jsonify([{
        'id': info.id,
        'info_type': info.info_type,
        'title': info.title,
        'description': info.description,
        'category': info.category,
        'created_at': info.created_at.isoformat(),
        'due_time': info.due_time.isoformat() if info.due_time else None
    } for info in infos]), 200

@process_bp.route('/info/<int:info_id>', methods=['GET'])
@jwt_required()
def get_info(info_id):
    """获取特定信息详情"""
    user_id = int(get_jwt_identity())
    
    info = UserInfo.query.filter_by(id=info_id, user_id=user_id).first()
    if not info:
        return jsonify({'error': '信息不存在'}), 404
    
    return jsonify({
        'id': info.id,
        'info_type': info.info_type,
        'content': info.content,
        'category': info.category,
        'title': info.title,
        'description': info.description,
        'created_at': info.created_at.isoformat(),
        'updated_at': info.updated_at.isoformat() if info.updated_at else None,
        'due_time': info.due_time.isoformat() if info.due_time else None
    }), 200


@process_bp.route('/info/<int:info_id>', methods=['PUT'])
@jwt_required()
def update_info(info_id):
    """编辑更新指定信息项"""
    user_id = int(get_jwt_identity())
    data = request.get_json()
    
    # 验证信息项存在且属于当前用户
    info = UserInfo.query.filter_by(id=info_id, user_id=user_id).first()
    if not info:
        return jsonify({'error': '信息不存在或无权编辑'}), 404
    
    try:
        # 更新可编辑字段
        if 'title' in data:
            info.title = data['title']
        if 'description' in data:
            info.description = data['description']
            # 如果更新了描述，重新提取时间信息
            due_time_str = extract_time_reference(data['description'])
            if due_time_str:
                try:
                    if ' ' in due_time_str:  # 包含时间
                        info.due_time = datetime.strptime(due_time_str, '%Y-%m-%d %H:%M')
                    else:  # 只有日期
                        info.due_time = datetime.strptime(due_time_str, '%Y-%m-%d')
                except ValueError:
                    info.due_time = None
        if 'category' in data:
            info.category = data['category']
        if 'metadata_info' in data:
            info.metadata_info = data['metadata_info']
        
        # 更新更新时间
        info.updated_at = beijing_time()
        
        db.session.commit()
        
        return jsonify({
            'message': '信息项更新成功',
            'info_item': {
                'id': info.id,
                'title': info.title,
                'description': info.description,
                'category': info.category,
                'updated_at': info.updated_at.isoformat(),
                'due_time': info.due_time.isoformat() if info.due_time else None
            }
        }), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': f'更新信息项失败: {str(e)}'}), 500


@process_bp.route('/info/<int:info_id>', methods=['DELETE'])
@jwt_required()
def delete_info(info_id):
    """删除指定信息项"""
    user_id = int(get_jwt_identity())
    
    # 验证信息项存在且属于当前用户
    info = UserInfo.query.filter_by(id=info_id, user_id=user_id).first()
    if not info:
        return jsonify({'error': '信息不存在或无权删除'}), 404
    
    try:
        # 如果是图片类型，检查是否需要删除实际文件
        if info.info_type == 'image':
            file_path = info.content
            if os.path.exists(file_path):
                try:
                    os.remove(file_path)
                except Exception as e:
                    # 记录错误但不中断流程
                    print(f"删除图片文件失败: {e}")
        
        # 从数据库中删除信息项
        db.session.delete(info)
        db.session.commit()
        
        return jsonify({'message': '信息项删除成功'}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': f'删除信息项失败: {str(e)}'}), 500