import queue
from flask import Blueprint, request, jsonify, current_app
from flask_jwt_extended import create_access_token, get_jwt
from app.models.user_info import User,TokenBlocklist
from app.extensions import db
from app.utils.auth import verify_password
from datetime import datetime
from utils.client import ASEngineClient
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