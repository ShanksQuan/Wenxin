from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.models import User, WeeklyTask, WeeklySchedule, WeeklyNotification
from app.extensions import db
from datetime import datetime, timedelta

# 生成时间槽的辅助函数
def build_time_slots():
    slots = []
    morning_starts = ['08:00','08:30','09:00','09:30','10:00','10:30']
    for s in morning_starts:
        h, m = map(int, s.split(':'))
        end_h = h
        end_m = m + 30
        if end_m >= 60:
            end_h += 1
            end_m -= 60
        slots.append(f"{s} - {end_h:02d}:{end_m:02d}")
    afternoon_starts = ['13:00','13:30','14:00','14:30','15:00','15:30','16:00','16:30']
    for s in afternoon_starts:
        h, m = map(int, s.split(':'))
        end_h = h
        end_m = m + 30
        if end_m >= 60:
            end_h += 1
            end_m -= 60
        slots.append(f"{s} - {end_h:02d}:{end_m:02d}")
    night_starts = ['18:30','19:00','19:30','20:00','20:30']
    for s in night_starts:
        h, m = map(int, s.split(':'))
        end_h = h
        end_m = m + 30
        if end_m >= 60:
            end_h += 1
            end_m -= 60
        slots.append(f"{s} - {end_h:02d}:{end_m:02d}")
    return slots

# 创建蓝图
weekly_bp = Blueprint('weekly', __name__)

# 获取周表状态
@weekly_bp.route('/api/weekly/state', methods=['GET'])
@jwt_required()
def get_weekly_state():
    user_id = get_jwt_identity()
    
    # 获取用户
    user = User.query.get(user_id)
    if not user:
        return jsonify({'error': 'User not found'}), 404
    
    # 生成时间槽
    time_slots = build_time_slots()
    
    # 获取用户的任务
    tasks = WeeklyTask.query.filter_by(user_id=user_id).all()
    tasks_data = [{'id': task.id, 'title': task.title, 'color': task.color} for task in tasks]
    
    # 获取用户的日程
    schedules = WeeklySchedule.query.filter_by(user_id=user_id).all()
    # 初始化日程矩阵
    schedule_matrix = []
    for day in range(7):
        day_slots = [None] * len(time_slots)
        schedule_matrix.append(day_slots)
    # 填充日程矩阵
    for schedule in schedules:
        if 0 <= schedule.day_index < 7 and 0 <= schedule.slot_index < len(time_slots):
            schedule_matrix[schedule.day_index][schedule.slot_index] = schedule.task_id
    
    # 初始化完成状态矩阵
    completed_matrix = []
    for day in range(7):
        day_slots = [False] * len(time_slots)
        completed_matrix.append(day_slots)
    # 填充完成状态矩阵
    for schedule in schedules:
        if 0 <= schedule.day_index < 7 and 0 <= schedule.slot_index < len(time_slots):
            completed_matrix[schedule.day_index][schedule.slot_index] = schedule.completed
    
    # 获取用户的通知
    notifications = WeeklyNotification.query.filter_by(user_id=user_id).order_by(WeeklyNotification.created_at.desc()).all()
    notifications_data = [{
        'id': notification.id,
        'title': notification.title,
        'content': notification.content,
        'time': notification.time.isoformat(),
        'unread': notification.unread,
        'pinned': notification.pinned
    } for notification in notifications]
    
    # 获取任务优先级（按创建时间排序）
    priority = [task.id for task in tasks]
    
    return jsonify({
        'timeSlots': time_slots,
        'tasks': tasks_data,
        'schedule': schedule_matrix,
        'completed': completed_matrix,
        'notifications': notifications_data,
        'priority': priority
    })

# 设置某个时段的任务
@weekly_bp.route('/api/weekly/slot', methods=['POST'])
@jwt_required()
def set_task_at():
    user_id = get_jwt_identity()
    data = request.json
    
    day = data.get('day')
    slot = data.get('slot')
    task_id = data.get('taskId')
    
    if day is None or slot is None:
        return jsonify({'error': 'Missing day or slot parameter'}), 400
    
    # 生成时间槽以验证slot范围
    time_slots = build_time_slots()
    if not (0 <= day < 7 and 0 <= slot < len(time_slots)):
        return jsonify({'error': 'Invalid day or slot'}), 400
    
    # 处理taskId参数
    if task_id:
        # 判断taskId是否为数字（整数或纯数字字符串）
        is_numeric = False
        if isinstance(task_id, int):
            is_numeric = True
        elif isinstance(task_id, str) and task_id.isdigit():
            task_id = int(task_id)
            is_numeric = True
        
        if is_numeric:
            # 如果是数字，检查任务是否存在且属于该用户
            task = WeeklyTask.query.filter_by(id=task_id, user_id=user_id).first()
            if not task:
                return jsonify({'error': 'Task not found'}), 404
        else:
            # 如果是非数字字符串，创建新任务
            new_task = WeeklyTask(
                user_id=user_id,
                title=task_id,  # 使用字符串作为标题
                color='#EAD7FF'  # 默认颜色
            )
            db.session.add(new_task)
            db.session.flush()  # 获取新任务的ID
            task_id = new_task.id
    
    # 检查是否已存在该时段的日程
    existing_schedule = WeeklySchedule.query.filter_by(
        user_id=user_id,
        day_index=day,
        slot_index=slot
    ).first()
    
    if existing_schedule:
        # 更新现有日程
        existing_schedule.task_id = task_id
    else:
        # 创建新日程
        new_schedule = WeeklySchedule(
            user_id=user_id,
            task_id=task_id,
            day_index=day,
            slot_index=slot
        )
        db.session.add(new_schedule)
    
    db.session.commit()
    return jsonify({'success': True, 'task_id': task_id})

# 切换任务完成状态
@weekly_bp.route('/api/weekly/slot/complete', methods=['POST'])
@jwt_required()
def toggle_complete():
    user_id = get_jwt_identity()
    data = request.json
    
    day = data.get('day')
    slot = data.get('slot')
    
    if day is None or slot is None:
        return jsonify({'error': 'Missing day or slot parameter'}), 400
    
    # 查找该时段的日程
    schedule = WeeklySchedule.query.filter_by(
        user_id=user_id,
        day_index=day,
        slot_index=slot
    ).first()
    
    if not schedule:
        return jsonify({'error': 'Schedule not found'}), 404
    
    # 切换完成状态
    schedule.completed = not schedule.completed
    db.session.commit()
    
    return jsonify({'success': True, 'completed': schedule.completed})

# 添加通知
@weekly_bp.route('/api/weekly/notifications', methods=['POST'])
@jwt_required()
def add_notification():
    user_id = get_jwt_identity()
    data = request.json
    
    title = data.get('title')
    content = data.get('content')
    time = data.get('time')
    unread = data.get('unread', True)
    
    if not title or not content:
        return jsonify({'error': 'Missing title or content'}), 400
    
    # 创建通知
    new_notification = WeeklyNotification(
        user_id=user_id,
        title=title,
        content=content,
        time=datetime.fromisoformat(time) if time else datetime.utcnow() + timedelta(hours=8),
        unread=unread
    )
    
    db.session.add(new_notification)
    db.session.commit()
    
    return jsonify({
        'success': True,
        'notification': {
            'id': new_notification.id,
            'title': new_notification.title,
            'content': new_notification.content,
            'time': new_notification.time.isoformat(),
            'unread': new_notification.unread,
            'pinned': new_notification.pinned
        }
    })

# 删除通知
@weekly_bp.route('/api/weekly/notifications/<int:notification_id>', methods=['DELETE'])
@jwt_required()
def delete_notification(notification_id):
    user_id = get_jwt_identity()
    
    # 查找通知
    notification = WeeklyNotification.query.filter_by(
        id=notification_id,
        user_id=user_id
    ).first()
    
    if not notification:
        return jsonify({'error': 'Notification not found'}), 404
    
    # 删除通知
    db.session.delete(notification)
    db.session.commit()
    
    return jsonify({'success': True})

# 编辑通知
@weekly_bp.route('/api/weekly/notifications/<int:notification_id>', methods=['PUT'])
@jwt_required()
def edit_notification(notification_id):
    user_id = get_jwt_identity()
    data = request.json
    
    # 查找通知
    notification = WeeklyNotification.query.filter_by(
        id=notification_id,
        user_id=user_id
    ).first()
    
    if not notification:
        return jsonify({'error': 'Notification not found'}), 404
    
    # 更新通知
    if 'title' in data:
        notification.title = data['title']
    if 'content' in data:
        notification.content = data['content']
    if 'time' in data:
        notification.time = datetime.fromisoformat(data['time'])
    if 'unread' in data:
        notification.unread = data['unread']
    if 'pinned' in data:
        notification.pinned = data['pinned']
    
    db.session.commit()
    
    return jsonify({
        'success': True,
        'notification': {
            'id': notification.id,
            'title': notification.title,
            'content': notification.content,
            'time': notification.time.isoformat(),
            'unread': notification.unread,
            'pinned': notification.pinned
        }
    })

# 标记通知已读
@weekly_bp.route('/api/weekly/notifications/<int:notification_id>/read', methods=['POST'])
@jwt_required()
def mark_notification_read(notification_id):
    user_id = get_jwt_identity()
    data = request.json
    read = data.get('read', True)
    
    # 查找通知
    notification = WeeklyNotification.query.filter_by(
        id=notification_id,
        user_id=user_id
    ).first()
    
    if not notification:
        return jsonify({'error': 'Notification not found'}), 404
    
    # 更新未读状态
    notification.unread = not read
    db.session.commit()
    
    return jsonify({'success': True})

# 切换通知置顶状态
@weekly_bp.route('/api/weekly/notifications/<int:notification_id>/pin', methods=['POST'])
@jwt_required()
def toggle_pin_notification(notification_id):
    user_id = get_jwt_identity()
    
    # 查找通知
    notification = WeeklyNotification.query.filter_by(
        id=notification_id,
        user_id=user_id
    ).first()
    
    if not notification:
        return jsonify({'error': 'Notification not found'}), 404
    
    # 切换置顶状态
    notification.pinned = not notification.pinned
    db.session.commit()
    
    return jsonify({'success': True, 'pinned': notification.pinned})

# 创建任务
@weekly_bp.route('/api/weekly/tasks', methods=['POST'])
@jwt_required()
def create_task():
    user_id = get_jwt_identity()
    data = request.json
    
    title = data.get('title')
    color = data.get('color', '#EAD7FF')
    
    if not title:
        return jsonify({'error': 'Missing title'}), 400
    
    # 创建任务
    new_task = WeeklyTask(
        user_id=user_id,
        title=title,
        color=color
    )
    
    db.session.add(new_task)
    db.session.commit()
    
    return jsonify({
        'success': True,
        'task': {
            'id': new_task.id,
            'title': new_task.title,
            'color': new_task.color
        }
    })
