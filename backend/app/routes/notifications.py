"""
应用内通知中心路由。

GET    /api/notifications                获取通知列表（分页，支持 is_read 过滤）
GET    /api/notifications/unread_count   获取未读数量
PUT    /api/notifications/<id>/read      标记单条已读
PUT    /api/notifications/read_all       全部标记已读
DELETE /api/notifications/<id>           删除单条通知
GET    /api/notifications/stream         SSE 实时推送流（长连接）
"""

import json
import time
from datetime import datetime

from flask import Blueprint, jsonify, request, Response, stream_with_context
from flask_jwt_extended import get_jwt_identity, jwt_required

from app.extensions import db
from app.models.user_info import AppNotification, beijing_time

notifications_bp = Blueprint('notifications', __name__)


@notifications_bp.route('', methods=['GET'])
@jwt_required()
def list_notifications():
    """获取通知列表，支持 is_read 过滤和分页"""
    user_id = int(get_jwt_identity())
    is_read_param = request.args.get('is_read')  # '0'=未读, '1'=已读, 不传=全部
    page  = int(request.args.get('page',  1))
    limit = int(request.args.get('limit', 20))

    query = AppNotification.query.filter_by(user_id=user_id)

    if is_read_param == '0':
        query = query.filter_by(is_read=False)
    elif is_read_param == '1':
        query = query.filter_by(is_read=True)

    total = query.count()
    notifications = (
        query.order_by(AppNotification.created_at.desc())
        .offset((page - 1) * limit)
        .limit(limit)
        .all()
    )

    return jsonify({
        'total': total,
        'page': page,
        'items': [_serialize(n) for n in notifications],
    }), 200


@notifications_bp.route('/unread_count', methods=['GET'])
@jwt_required()
def unread_count():
    """快速获取未读数量，前端可用于徽标显示"""
    user_id = int(get_jwt_identity())
    count = AppNotification.query.filter_by(user_id=user_id, is_read=False).count()
    return jsonify({'unread_count': count}), 200


@notifications_bp.route('/<int:notif_id>/read', methods=['PUT'])
@jwt_required()
def mark_one_read(notif_id):
    """标记单条通知为已读"""
    user_id = int(get_jwt_identity())
    notif = AppNotification.query.filter_by(id=notif_id, user_id=user_id).first()
    if not notif:
        return jsonify({'error': '通知不存在'}), 404

    notif.is_read = True
    db.session.commit()
    return jsonify({'id': notif_id, 'is_read': True}), 200


@notifications_bp.route('/read_all', methods=['PUT'])
@jwt_required()
def mark_all_read():
    """将当前用户所有未读通知标记为已读"""
    user_id = int(get_jwt_identity())
    updated = AppNotification.query.filter_by(user_id=user_id, is_read=False).update(
        {'is_read': True}, synchronize_session=False
    )
    db.session.commit()
    return jsonify({'updated': updated}), 200


@notifications_bp.route('/<int:notif_id>', methods=['DELETE'])
@jwt_required()
def delete_notification(notif_id):
    """删除单条通知"""
    user_id = int(get_jwt_identity())
    notif = AppNotification.query.filter_by(id=notif_id, user_id=user_id).first()
    if not notif:
        return jsonify({'error': '通知不存在'}), 404

    db.session.delete(notif)
    db.session.commit()
    return jsonify({'message': '已删除'}), 200


@notifications_bp.route('/stream', methods=['GET'])
@jwt_required()
def notification_stream():
    """
    SSE 长连接推送端点。

    每 10 秒轮询一次数据库，有新通知则推送；无新通知则推送 ping 保活。
    客户端断开连接后生成器自动退出。

    SSE 事件格式：
      data: {"event": "notification", "item": {...}}  ← 新通知
      data: {"event": "ping"}                          ← 保活
    """
    user_id = int(get_jwt_identity())

    def generate():
        last_check = beijing_time()
        while True:
            try:
                now = beijing_time()
                new_notifs = AppNotification.query.filter(
                    AppNotification.user_id == user_id,
                    AppNotification.created_at > last_check,
                    AppNotification.is_read == False,
                ).order_by(AppNotification.created_at.asc()).all()

                if new_notifs:
                    for n in new_notifs:
                        payload = json.dumps(
                            {'event': 'notification', 'item': _serialize(n)},
                            ensure_ascii=False,
                        )
                        yield f'data: {payload}\n\n'
                    last_check = new_notifs[-1].created_at
                else:
                    yield f'data: {json.dumps({"event": "ping"})}\n\n'

            except GeneratorExit:
                break
            except Exception as e:
                print(f'[notification_stream] 推送异常: {e}')
                yield f'data: {json.dumps({"event": "ping"})}\n\n'

            time.sleep(10)

    return Response(
        stream_with_context(generate()),
        mimetype='text/event-stream',
        headers={
            'Cache-Control': 'no-cache',
            'X-Accel-Buffering': 'no',
            'Connection': 'keep-alive',
        },
    )


# ──────────────────────────────────────────────────────────────────────────────
# 内部工具函数（供 scheduler/jobs.py 调用）
# ──────────────────────────────────────────────────────────────────────────────

def create_notification(user_id: int, type_: str, title: str, content: str,
                         related_id: int = None, related_type: str = None):
    """
    写入一条应用内通知。调度器 jobs 调用此函数。
    在 app context 内调用，异常时静默失败，不影响主流程。
    """
    try:
        notif = AppNotification(
            user_id=user_id,
            type=type_,
            title=title,
            content=content,
            related_id=related_id,
            related_type=related_type,
        )
        db.session.add(notif)
        db.session.flush()   # 不单独 commit，随外层事务提交
    except Exception as e:
        print(f'[create_notification] 写入失败 user={user_id}: {e}')


# ──────────────────────────────────────────────────────────────────────────────
# 序列化
# ──────────────────────────────────────────────────────────────────────────────

def _serialize(n: AppNotification) -> dict:
    return {
        'id':           n.id,
        'type':         n.type,
        'title':        n.title,
        'content':      n.content,
        'related_id':   n.related_id,
        'related_type': n.related_type,
        'is_read':      n.is_read,
        'created_at':   n.created_at.isoformat(),
    }
