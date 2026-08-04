from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.models.user_info import Task, Schedule
from app.extensions import db
from datetime import datetime, timedelta, date
import pytz

tasks_bp = Blueprint('tasks', __name__)

_BEIJING_TZ = pytz.timezone('Asia/Shanghai')


def _beijing_now():
    return datetime.now(_BEIJING_TZ).replace(tzinfo=None)


def _parse_datetime(s):
    """解析 YYYY-MM-DD HH:MM 或 YYYY-MM-DD"""
    if not s:
        return None
    for fmt in ('%Y-%m-%d %H:%M', '%Y-%m-%d'):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            pass
    return None


def _generate_recurring_schedules(task, start_date, end_date):
    """
    按需生成 [start_date, end_date] 范围内的重复日程实例。
    只生成还不存在的日期，避免重复。
    """
    if not task.is_recurring or not task.recur_rule:
        return []

    rule = task.recur_rule
    rule_type = rule.get('type')

    existing_dates = {
        s.actual_date
        for s in Schedule.query.filter(
            Schedule.task_id == task.id,
            Schedule.actual_date >= start_date,
            Schedule.actual_date <= end_date
        ).all()
    }

    new_schedules = []
    cur = start_date

    # 重复规则截止
    recur_end = task.recur_end_date if task.recur_end_date else date(2099, 12, 31)
    effective_end = min(end_date, recur_end)

    while cur <= effective_end:
        should_add = False

        if rule_type == 'daily':
            should_add = True

        elif rule_type == 'weekly':
            weekdays = rule.get('weekdays', [])
            # weekday(): 0=Mon, 6=Sun
            if cur.weekday() in weekdays:
                should_add = True

        elif rule_type == 'monthly':
            day = rule.get('day', 1)
            if cur.day == day:
                should_add = True

        if should_add and cur not in existing_dates:
            new_schedules.append(Schedule(
                user_id=task.user_id,
                task_id=task.id,
                title=task.title,
                actual_date=cur,
                completed=False,
                color='#EAD7FF',
                reminded=False
            ))

        cur += timedelta(days=1)

    return new_schedules


# ============================================================
# Tasks CRUD
# ============================================================

@tasks_bp.route('/api/tasks', methods=['GET'])
@jwt_required()
def get_tasks():
    user_id = int(get_jwt_identity())
    status = request.args.get('status', 'all')
    category = request.args.get('category')
    priority = request.args.get('priority', type=int)
    days_ahead = request.args.get('days_ahead', type=int)
    limit = request.args.get('limit', 20, type=int)

    q = Task.query.filter_by(user_id=user_id)

    if status != 'all':
        q = q.filter(Task.status == status)
    if category:
        q = q.filter(Task.category == category)
    if priority:
        q = q.filter(Task.priority == priority)
    if days_ahead is not None:
        now = _beijing_now()
        cutoff = now + timedelta(days=days_ahead)
        q = q.filter(Task.deadline != None, Task.deadline >= now, Task.deadline <= cutoff)

    tasks = q.order_by(Task.deadline.asc().nullslast(), Task.priority.desc()).limit(limit).all()

    return jsonify({
        'tasks': [_task_to_dict(t) for t in tasks],
        'count': len(tasks)
    })


@tasks_bp.route('/api/tasks', methods=['POST'])
@jwt_required()
def create_task():
    user_id = int(get_jwt_identity())
    data = request.get_json() or {}

    title = data.get('title', '').strip()
    if not title:
        return jsonify({'error': '标题不能为空'}), 400

    task = Task(
        user_id=user_id,
        title=title,
        description=data.get('description', ''),
        category=data.get('category', 'work'),
        priority=data.get('priority', 2),
        status='todo',
        deadline=_parse_datetime(data.get('deadline')),
        estimated_minutes=data.get('estimated_minutes'),
        is_recurring=data.get('is_recurring', False),
        recur_rule=data.get('recur_rule'),
        recur_end_date=(
            datetime.strptime(data['recur_end_date'], '%Y-%m-%d').date()
            if data.get('recur_end_date') else None
        )
    )
    db.session.add(task)
    db.session.commit()
    return jsonify(_task_to_dict(task)), 201


@tasks_bp.route('/api/tasks/<int:task_id>', methods=['PUT'])
@jwt_required()
def update_task(task_id):
    user_id = int(get_jwt_identity())
    task = Task.query.filter_by(id=task_id, user_id=user_id).first_or_404()
    data = request.get_json() or {}

    for field in ('title', 'description', 'category', 'priority', 'status',
                  'estimated_minutes', 'is_recurring', 'recur_rule'):
        if field in data:
            setattr(task, field, data[field])

    if 'deadline' in data:
        task.deadline = _parse_datetime(data['deadline'])

    if 'recur_end_date' in data:
        task.recur_end_date = (
            datetime.strptime(data['recur_end_date'], '%Y-%m-%d').date()
            if data['recur_end_date'] else None
        )

    db.session.commit()
    return jsonify(_task_to_dict(task))


@tasks_bp.route('/api/tasks/<int:task_id>', methods=['DELETE'])
@jwt_required()
def delete_task(task_id):
    user_id = int(get_jwt_identity())
    task = Task.query.filter_by(id=task_id, user_id=user_id).first_or_404()
    db.session.delete(task)
    db.session.commit()
    return jsonify({'message': f'任务"{task.title}"已删除'})


# ============================================================
# Schedules (按日期的日程块)
# ============================================================

@tasks_bp.route('/api/schedules', methods=['GET'])
@jwt_required()
def get_schedules():
    """
    获取指定日期范围内的日程，自动按需生成重复任务实例。
    参数：start=YYYY-MM-DD, end=YYYY-MM-DD（默认今天到7天后）
    """
    user_id = int(get_jwt_identity())
    today = _beijing_now().date()

    start_str = request.args.get('start')
    end_str = request.args.get('end')

    try:
        start = datetime.strptime(start_str, '%Y-%m-%d').date() if start_str else today
        end = datetime.strptime(end_str, '%Y-%m-%d').date() if end_str else today + timedelta(days=6)
    except ValueError:
        return jsonify({'error': '日期格式错误，使用 YYYY-MM-DD'}), 400

    # 按需生成重复任务日程
    recurring_tasks = Task.query.filter_by(user_id=user_id, is_recurring=True).filter(
        Task.status.in_(['todo', 'in_progress'])
    ).all()

    new_schedules = []
    for task in recurring_tasks:
        new_schedules.extend(_generate_recurring_schedules(task, start, end))

    if new_schedules:
        db.session.add_all(new_schedules)
        db.session.commit()

    schedules = Schedule.query.filter(
        Schedule.user_id == user_id,
        Schedule.actual_date >= start,
        Schedule.actual_date <= end
    ).order_by(Schedule.actual_date.asc(), Schedule.slot_index.asc()).all()

    return jsonify({
        'schedules': [_schedule_to_dict(s) for s in schedules],
        'count': len(schedules)
    })


@tasks_bp.route('/api/schedules', methods=['POST'])
@jwt_required()
def create_schedule():
    user_id = int(get_jwt_identity())
    data = request.get_json() or {}

    actual_date_str = data.get('actual_date')
    if not actual_date_str:
        return jsonify({'error': '缺少 actual_date'}), 400

    try:
        actual_date = datetime.strptime(actual_date_str, '%Y-%m-%d').date()
    except ValueError:
        return jsonify({'error': '日期格式错误，使用 YYYY-MM-DD'}), 400

    schedule = Schedule(
        user_id=user_id,
        task_id=data.get('task_id'),
        title=data.get('title', ''),
        actual_date=actual_date,
        slot_index=data.get('slot_index'),
        start_time=(
            datetime.strptime(data['start_time'], '%H:%M').time()
            if data.get('start_time') else None
        ),
        end_time=(
            datetime.strptime(data['end_time'], '%H:%M').time()
            if data.get('end_time') else None
        ),
        completed=data.get('completed', False),
        color=data.get('color', '#EAD7FF')
    )
    db.session.add(schedule)
    db.session.commit()
    return jsonify(_schedule_to_dict(schedule)), 201


@tasks_bp.route('/api/schedules/<int:schedule_id>', methods=['PUT'])
@jwt_required()
def update_schedule(schedule_id):
    user_id = int(get_jwt_identity())
    schedule = Schedule.query.filter_by(id=schedule_id, user_id=user_id).first_or_404()
    data = request.get_json() or {}

    for field in ('title', 'slot_index', 'completed', 'color', 'reminded'):
        if field in data:
            setattr(schedule, field, data[field])

    if 'actual_date' in data:
        try:
            schedule.actual_date = datetime.strptime(data['actual_date'], '%Y-%m-%d').date()
        except ValueError:
            return jsonify({'error': '日期格式错误'}), 400

    if 'start_time' in data:
        schedule.start_time = (
            datetime.strptime(data['start_time'], '%H:%M').time()
            if data['start_time'] else None
        )
    if 'end_time' in data:
        schedule.end_time = (
            datetime.strptime(data['end_time'], '%H:%M').time()
            if data['end_time'] else None
        )

    db.session.commit()
    return jsonify(_schedule_to_dict(schedule))


@tasks_bp.route('/api/schedules/<int:schedule_id>', methods=['DELETE'])
@jwt_required()
def delete_schedule(schedule_id):
    user_id = int(get_jwt_identity())
    schedule = Schedule.query.filter_by(id=schedule_id, user_id=user_id).first_or_404()
    db.session.delete(schedule)
    db.session.commit()
    return jsonify({'message': '日程已删除'})


# ============================================================
# Serializers
# ============================================================

def _task_to_dict(t):
    return {
        'id': t.id,
        'title': t.title,
        'description': t.description,
        'category': t.category,
        'priority': t.priority,
        'status': t.status,
        'deadline': t.deadline.strftime('%Y-%m-%d %H:%M') if t.deadline else None,
        'estimated_minutes': t.estimated_minutes,
        'is_recurring': t.is_recurring,
        'recur_rule': t.recur_rule,
        'recur_end_date': t.recur_end_date.isoformat() if t.recur_end_date else None,
        'created_at': t.created_at.strftime('%Y-%m-%d %H:%M') if t.created_at else None,
        'updated_at': t.updated_at.strftime('%Y-%m-%d %H:%M') if t.updated_at else None,
    }


def _schedule_to_dict(s):
    return {
        'id': s.id,
        'task_id': s.task_id,
        'title': s.title or (s.task.title if s.task_id and s.task else ''),
        'actual_date': s.actual_date.isoformat() if s.actual_date else None,
        'slot_index': s.slot_index,
        'start_time': s.start_time.strftime('%H:%M') if s.start_time else None,
        'end_time': s.end_time.strftime('%H:%M') if s.end_time else None,
        'completed': s.completed,
        'color': s.color,
        'reminded': s.reminded,
        'created_at': s.created_at.strftime('%Y-%m-%d %H:%M') if s.created_at else None,
    }
