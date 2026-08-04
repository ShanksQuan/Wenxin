import os
import uuid
from datetime import datetime
from flask import Blueprint, request, jsonify, current_app
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.extensions import db
from app.models.user_info import UserInfo, Conversation, beijing_time
from app.utils.ai_process import process_text_with_ai, process_image_with_ai
from app.models.mongodb import mongo_manager

process_bp = Blueprint('process', __name__)

ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'txt'}


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def _save_to_knowledge_base(user_id, info_items):
    """保存信息到 MongoDB 知识库（MongoDB 不可用时静默失败）"""
    for item in info_items:
        try:
            knowledge_item = {
                'content': item.get('content', item.get('description', '')),
                'title': item.get('title', '未命名'),
                'category': item.get('category', 'general'),
                'source': 'user_upload'
            }
            mongo_manager.store_knowledge_item(user_id, knowledge_item)
        except Exception as e:
            print(f"知识库写入失败（静默降级）: {e}")


@process_bp.route('/upload', methods=['POST'])
@jwt_required()
def upload_info():
    """上传信息并进行分类处理"""
    user_id = int(get_jwt_identity())

    conversation_id = request.form.get('conversation_id')
    if not conversation_id:
        return jsonify({'error': '缺少conversation_id参数（必须指定对话）'}), 400
    try:
        conversation_id = int(conversation_id)
    except ValueError:
        return jsonify({'error': 'conversation_id必须是整数'}), 400

    conversation = Conversation.query.filter_by(id=conversation_id, user_id=user_id).first()
    if not conversation:
        return jsonify({'error': '对话不存在或无权访问'}), 404

    count = UserInfo.query.filter_by(conversation_id=conversation_id).count()
    is_first_upload = count == 0

    if 'file' not in request.files and 'text' not in request.form:
        return jsonify({'error': '没有提供文件或文本内容'}), 400

    info_items = []
    user_infos = []

    # 处理文件上传
    if 'file' in request.files:
        file = request.files['file']
        if file and allowed_file(file.filename):
            ext = file.filename.rsplit('.', 1)[1].lower()
            info_type = 'image' if ext in ['png', 'jpg', 'jpeg'] else 'other'

            filename = str(uuid.uuid4()) + '.' + ext
            file_path = os.path.join(current_app.config.get('UPLOAD_FOLDER', 'uploads'), filename)
            os.makedirs(os.path.dirname(file_path) if os.path.dirname(file_path) else '.', exist_ok=True)
            file.save(file_path)

            info_items = process_image_with_ai(file_path)
        else:
            return jsonify({'error': '文件类型不支持'}), 400

    # 处理文本内容
    elif 'text' in request.form:
        info_type = 'text'
        content = request.form['text']

        try:
            extracted_items = process_text_with_ai(content)

            for item in extracted_items:
                extracted_date = item.get('date')
                due_time = None
                if extracted_date:
                    try:
                        due_time = datetime.strptime(str(extracted_date), '%Y-%m-%d')
                    except ValueError:
                        pass

                user_info = UserInfo(
                    user_id=user_id,
                    conversation_id=conversation_id,
                    info_type=info_type,
                    content=content,
                    category=item['category'],
                    title=item['title'],
                    description=item['description'],
                    amount=item.get('amount'),
                    due_time=due_time
                )
                db.session.add(user_info)
                user_infos.append(user_info)
                info_items.append({
                    'title': item['title'],
                    'category': item['category']
                })

            # 同步到知识库
            _save_to_knowledge_base(user_id, [
                {**item, 'content': content}
                for item in extracted_items
            ])

        except Exception as e:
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
            info_items.append({'title': '文本内容', 'category': 'temporary'})

    if is_first_upload and info_items:
        conversation.title = info_items[0]['title'][:50]
    db.session.commit()

    for i, user_info in enumerate(user_infos):
        if i < len(info_items):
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
    category = request.args.get('category')

    if category:
        infos = UserInfo.query.filter_by(user_id=user_id, category=category).order_by(UserInfo.created_at.desc()).all()
    else:
        infos = UserInfo.query.filter_by(user_id=user_id).order_by(UserInfo.created_at.desc()).all()

    return jsonify([{
        'id': info.id,
        'info_type': info.info_type,
        'title': info.title,
        'description': info.description,
        'category': info.category,
        'created_at': info.created_at.isoformat(),
        'due_time': info.due_time.isoformat() if info.due_time else None,
        'amount': info.amount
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
        'due_time': info.due_time.isoformat() if info.due_time else None,
        'amount': info.amount
    }), 200


@process_bp.route('/info/<int:info_id>', methods=['PUT'])
@jwt_required()
def update_info(info_id):
    """编辑更新指定信息项"""
    user_id = int(get_jwt_identity())
    data = request.get_json()

    info = UserInfo.query.filter_by(id=info_id, user_id=user_id).first()
    if not info:
        return jsonify({'error': '信息不存在或无权编辑'}), 404

    try:
        if 'title' in data:
            info.title = data['title']
        if 'description' in data:
            info.description = data['description']
        if 'category' in data:
            info.category = data['category']
        if 'metadata_info' in data:
            info.metadata_info = data['metadata_info']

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
                'due_time': info.due_time.isoformat() if info.due_time else None,
                'amount': info.amount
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

    info = UserInfo.query.filter_by(id=info_id, user_id=user_id).first()
    if not info:
        return jsonify({'error': '信息不存在或无权删除'}), 404

    try:
        if info.info_type == 'image':
            file_path = info.content
            if os.path.exists(file_path):
                try:
                    os.remove(file_path)
                except Exception as e:
                    print(f"删除图片文件失败: {e}")

        db.session.delete(info)
        db.session.commit()
        return jsonify({'message': '信息项删除成功'}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': f'删除信息项失败: {str(e)}'}), 500


@process_bp.route('/finance/summary', methods=['GET'])
@jwt_required()
def finance_summary():
    """按月聚合财务收支，供日历着色使用"""
    import calendar as _cal
    user_id = int(get_jwt_identity())
    year = request.args.get('year', type=int)
    month = request.args.get('month', type=int)
    if not year or not month:
        return jsonify({'error': '缺少year或month参数'}), 400

    last_day = _cal.monthrange(year, month)[1]
    start_dt = datetime(year, month, 1)
    end_dt = datetime(year, month, last_day, 23, 59, 59)

    records = UserInfo.query.filter(
        UserInfo.user_id == user_id,
        UserInfo.category == 'finance',
        UserInfo.amount != None,
        db.or_(
            db.and_(UserInfo.due_time != None,
                    UserInfo.due_time >= start_dt,
                    UserInfo.due_time <= end_dt),
            db.and_(UserInfo.due_time == None,
                    UserInfo.created_at >= start_dt,
                    UserInfo.created_at <= end_dt)
        )
    ).all()

    dates = {}
    total_income = 0.0
    total_expense = 0.0

    for r in records:
        effective_dt = r.due_time or r.created_at
        day_key = effective_dt.strftime('%Y-%m-%d')
        if day_key not in dates:
            dates[day_key] = {'income': 0.0, 'expense': 0.0, 'net': 0.0}
        amt = r.amount or 0.0
        if amt >= 0:
            dates[day_key]['income'] += amt
            total_income += amt
        else:
            dates[day_key]['expense'] += abs(amt)
            total_expense += abs(amt)
        dates[day_key]['net'] = dates[day_key]['income'] - dates[day_key]['expense']

    return jsonify({
        'dates': dates,
        'monthly': {
            'income': total_income,
            'expense': total_expense,
            'net': total_income - total_expense
        }
    }), 200
