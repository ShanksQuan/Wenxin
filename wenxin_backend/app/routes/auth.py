import queue
import os
import uuid
from flask import Blueprint, request, jsonify, current_app
from flask_jwt_extended import create_access_token, get_jwt, jwt_required, get_jwt_identity
from app.models.user_info import User,TokenBlocklist
from app.extensions import db
from app.utils.auth import verify_password
from datetime import datetime
from app.utils.client import ASEngineClient

# 允许的头像文件类型
ALLOWED_AVATAR_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}
auth_bp = Blueprint('auth', __name__)

@auth_bp.post('/register')
def register():
    """用户注册"""
    data = request.get_json()
    if not all(k in data for k in ['username', 'password', 'email']):
        return jsonify({'error': '缺少必要字段'}), 400
    
    if User.query.filter_by(username=data['username']).first():
        return jsonify({'error': '用户名已存在'}), 409
    
    new_user = User(
        username=data['username'],
        email=data['email']
    )
    new_user.set_password(data['password'])
    
    db.session.add(new_user)
    db.session.commit()
    
    return jsonify({'message': '注册成功'}), 201

@auth_bp.post('/login')
def login():
    """用户登录"""
    data = request.get_json()
    user = User.query.filter_by(username=data.get('username')).first()
    if not user or not verify_password(data.get('password'), user.password_hash):
        return jsonify({'error': '用户名或密码错误'}), 401
    current_app.extensions['user_2_ase_queue'][user.id] = queue.Queue()
    current_app.extensions['user_2_ase_client'][user.id] = ASEngineClient(
        current_app.config['AS_ENGINE_URL'], '/socket.io/7100eebf7a909e1ee3f4e06766f512f0358ecb6ac51d5434c17d31dd70890dc1', user.id)
    
    current_app.extensions['user_2_ase_client'][user.id].register_route_with_entry("test",
        callback=on_test_callback, 
        entry=current_app.extensions['user_2_ase_queue'][user.id],
        init_data={'id': user.id})
    access_token = create_access_token(identity=str(user.id))
    return jsonify(access_token=access_token), 200

def on_test_callback(entry, data, init_data=None):
    entry.put(data)

@auth_bp.post('/logout')
def logout():
    """用户退出登录"""
    jti = get_jwt()["jti"]
    now = datetime.utcnow()
    db.session.add(TokenBlocklist(jti=jti, created_at=now))
    db.session.commit()
    return jsonify(message="退出登录成功"), 200


def allowed_avatar_file(filename):
    """检查文件是否为允许的头像类型"""
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_AVATAR_EXTENSIONS


@auth_bp.route('/profile', methods=['GET'])
@jwt_required()
def get_profile():
    """获取当前用户资料"""
    user_id = int(get_jwt_identity())
    
    user = User.query.get(user_id)
    if not user:
        return jsonify({'error': '用户不存在'}), 404
    
    return jsonify({
        'id': user.id,
        'username': user.username,
        'email': user.email,
        'nickname': user.nickname or user.username,
        'bio': user.bio,
        'avatar': user.avatar,
        'created_at': user.created_at.isoformat(),
        'updated_at': user.updated_at.isoformat() if user.updated_at else None
    }), 200


@auth_bp.route('/profile', methods=['PUT'])
@jwt_required()
def update_profile():
    """更新用户资料"""
    user_id = int(get_jwt_identity())
    data = request.get_json()
    
    user = User.query.get(user_id)
    if not user:
        return jsonify({'error': '用户不存在'}), 404
    
    # 允许更新的字段
    allowed_fields = ['nickname', 'bio']
    update_data = {}
    
    for field in allowed_fields:
        if field in data:
            update_data[field] = data[field]
    
    # 更新用户资料
    user.update_profile(**update_data)
    
    try:
        db.session.commit()
        return jsonify({
            'message': '资料更新成功',
            'user': {
                'id': user.id,
                'username': user.username,
                'email': user.email,
                'nickname': user.nickname or user.username,
                'bio': user.bio,
                'avatar': user.avatar,
                'updated_at': user.updated_at.isoformat()
            }
        }), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': f'更新失败: {str(e)}'}), 500


@auth_bp.route('/avatar', methods=['POST'])
@jwt_required()
def upload_avatar():
    """上传用户头像"""
    user_id = int(get_jwt_identity())
    
    user = User.query.get(user_id)
    if not user:
        return jsonify({'error': '用户不存在'}), 404
    
    # 检查是否有文件
    if 'avatar' not in request.files:
        return jsonify({'error': '未提供头像文件'}), 400
    
    file = request.files['avatar']
    if file.filename == '':
        return jsonify({'error': '未选择文件'}), 400
    
    if file and allowed_avatar_file(file.filename):
        # 生成唯一文件名
        filename = f"avatar_{user_id}_{str(uuid.uuid4())}.{file.filename.rsplit('.', 1)[1].lower()}"
        upload_folder = current_app.config.get('UPLOAD_FOLDER', 'uploads')
        avatar_folder = os.path.join(upload_folder, 'avatars')
        
        # 确保目录存在
        os.makedirs(avatar_folder, exist_ok=True)
        
        # 保存文件
        file_path = os.path.join(avatar_folder, filename)
        file.save(file_path)
        
        # 更新用户头像路径
        # 删除旧头像（如果不是默认头像）
        if user.avatar != 'default_avatar.png' and user.avatar:
            old_avatar_path = os.path.join(avatar_folder, user.avatar)
            if os.path.exists(old_avatar_path):
                try:
                    os.remove(old_avatar_path)
                except Exception as e:
                    print(f"删除旧头像失败: {e}")
        
        # 更新数据库中的头像路径
        user.avatar = f"avatars/{filename}"
        
        try:
            db.session.commit()
            return jsonify({
                'message': '头像上传成功',
                'avatar': user.avatar
            }), 200
        except Exception as e:
            db.session.rollback()
            # 如果数据库提交失败，删除上传的文件
            if os.path.exists(file_path):
                os.remove(file_path)
            return jsonify({'error': f'上传失败: {str(e)}'}), 500
    else:
        return jsonify({'error': '不支持的文件类型'}), 400


@auth_bp.route('/change-password', methods=['POST'])
@jwt_required()
def change_password():
    """修改密码"""
    user_id = int(get_jwt_identity())
    data = request.get_json()
    
    # 验证参数
    if not all(k in data for k in ['old_password', 'new_password']):
        return jsonify({'error': '缺少必要参数'}), 400
    
    user = User.query.get(user_id)
    if not user:
        return jsonify({'error': '用户不存在'}), 404
    
    # 验证旧密码
    if not verify_password(data['old_password'], user.password_hash):
        return jsonify({'error': '旧密码错误'}), 401
    
    # 设置新密码
    user.set_password(data['new_password'])
    
    try:
        db.session.commit()
        return jsonify({'message': '密码修改成功'}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': f'修改失败: {str(e)}'}), 500