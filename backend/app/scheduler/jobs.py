"""
APScheduler 定时任务模块（阶段五：推送通知）

任务清单：
  - reminder_scan: 每分钟扫描，提前 N 分钟推送日程提醒（不调用 AI）
  - overdue_scan:  每天 00:05 将已过期未完成任务标记为 cancelled
"""

from datetime import datetime, timedelta
import pytz

_BEIJING_TZ = pytz.timezone('Asia/Shanghai')


def _beijing_now():
    return datetime.now(_BEIJING_TZ).replace(tzinfo=None)


# slot_index → 时间点（每槽开始时间）
_SLOT_TIMES = [
    (8, 0), (8, 30), (9, 0), (9, 30), (10, 0), (10, 30),
    (13, 0), (13, 30), (14, 0), (14, 30), (15, 0), (15, 30), (16, 0), (16, 30),
    (18, 30), (19, 0), (19, 30), (20, 0), (20, 30)
]


def _resolve_schedule_time(schedule):
    """将日程的时间信息解析为 datetime，优先用 start_time，其次 slot_index"""
    if schedule.start_time:
        return datetime.combine(schedule.actual_date, schedule.start_time)
    if schedule.slot_index is not None and 0 <= schedule.slot_index < len(_SLOT_TIMES):
        h, m = _SLOT_TIMES[schedule.slot_index]
        from datetime import time
        return datetime.combine(schedule.actual_date, time(h, m))
    return None


def _datetime_end_of_day(d):
    from datetime import time
    return datetime.combine(d, time(23, 59, 59))


def reminder_scan():
    from app.models.user_info import Schedule, PushConfig, AppNotification
    from app.extensions import db
    from app.channels.wecom import send_wecom_message

    try:
        now = _beijing_now()
        configs = PushConfig.query.filter_by(is_enabled=True, channel='wecom').all()

        for cfg in configs:
            advance = timedelta(minutes=cfg.reminder_advance_minutes)
            window_start = now + advance - timedelta(seconds=30)
            window_end = now + advance + timedelta(seconds=30)

            today = now.date()
            due_schedules = Schedule.query.filter(
                Schedule.user_id == cfg.user_id,
                Schedule.reminded == False,
                Schedule.completed == False,
                Schedule.actual_date == today
            ).all()

            for schedule in due_schedules:
                schedule_time = _resolve_schedule_time(schedule)
                if schedule_time is None:
                    continue

                if window_start <= schedule_time <= window_end:
                    title = schedule.title or '日程提醒'
                    msg = (
                        f'⏰ 提醒：{title}\n'
                        f'时间：{schedule_time.strftime("%H:%M")}\n'
                        f'提前 {cfg.reminder_advance_minutes} 分钟通知'
                    )
                    if cfg.channel_user_id:
                        try:
                            send_wecom_message(cfg.channel_user_id, msg)
                        except Exception as e:
                            print(f"[reminder_scan] 发送推送失败 user={cfg.user_id}: {e}")

                    # 同步写入应用内通知
                    try:
                        notif = AppNotification(
                            user_id=cfg.user_id,
                            type='reminder',
                            title=f'⏰ {title}',
                            content=msg,
                            related_id=schedule.id,
                            related_type='schedule',
                        )
                        db.session.add(notif)
                    except Exception as e:
                        print(f"[reminder_scan] 写入应用通知失败 user={cfg.user_id}: {e}")

                    schedule.reminded = True

        db.session.commit()

    except Exception as e:
        print(f"[reminder_scan] 扫描异常: {e}")


def overdue_scan():
    from app.models.user_info import Task
    from app.extensions import db

    try:
        now = _beijing_now()
        updated = Task.query.filter(
            Task.deadline != None,
            Task.deadline < now,
            Task.status.in_(['todo', 'in_progress'])
        ).update({'status': 'cancelled'}, synchronize_session=False)

        db.session.commit()
        print(f"[overdue_scan] 已将 {updated} 个逾期任务标记为 cancelled")

    except Exception as e:
        print(f"[overdue_scan] 扫描异常: {e}")


def deadline_reminder():
    from app.models.user_info import Task, Schedule, PushConfig, AppNotification
    from app.channels.wecom import send_wecom_message

    try:
        today = _beijing_now().date()
        tomorrow = today + timedelta(days=1)
        weekday_names = ['周一', '周二', '周三', '周四', '周五', '周六', '周日']
        today_label = f'{weekday_names[today.weekday()]}（{today.strftime("%m月%d日")}）'

        configs = PushConfig.query.filter_by(is_enabled=True, channel='wecom').all()

        for cfg in configs:
            if not cfg.channel_user_id:
                continue

            lines = [f'🌅 早上好！今天是 {today_label}']

            schedules = Schedule.query.filter(
                Schedule.user_id == cfg.user_id,
                Schedule.actual_date == today,
                Schedule.completed == False
            ).order_by(Schedule.slot_index.asc()).all()

            if schedules:
                lines.append('\n📅 今日日程：')
                slot_times = [
                    '08:00', '08:30', '09:00', '09:30', '10:00', '10:30',
                    '13:00', '13:30', '14:00', '14:30', '15:00', '15:30', '16:00', '16:30',
                    '18:30', '19:00', '19:30', '20:00', '20:30'
                ]
                for s in schedules:
                    if s.start_time:
                        time_str = s.start_time.strftime('%H:%M')
                    elif s.slot_index is not None and 0 <= s.slot_index < len(slot_times):
                        time_str = slot_times[s.slot_index]
                    else:
                        time_str = '时间未定'
                    lines.append(f'  • {time_str} {s.title or "未命名"}')

            tasks = Task.query.filter(
                Task.user_id == cfg.user_id,
                Task.deadline != None,
                Task.status.in_(['todo', 'in_progress']),
                Task.deadline <= _datetime_end_of_day(tomorrow)
            ).order_by(Task.deadline.asc()).all()

            if tasks:
                lines.append('\n📌 近期截止任务：')
                priority_names = {1: '低', 2: '中', 3: '高', 4: '紧急'}
                for t in tasks:
                    day_label = '今天' if t.deadline.date() == today else '明天'
                    priority = priority_names.get(t.priority, '')
                    lines.append(f'  • [{priority}] {t.title} — {day_label} {t.deadline.strftime("%H:%M")}')

            if len(lines) == 1:
                lines.append('\n今天暂无安排，好好休息 😊')

            full_msg = '\n'.join(lines)
            try:
                send_wecom_message(cfg.channel_user_id, full_msg)
            except Exception as e:
                print(f"[deadline_reminder] 发送失败 user={cfg.user_id}: {e}")

            # 同步写入应用内通知
            try:
                from app.extensions import db
                notif = AppNotification(
                    user_id=cfg.user_id,
                    type='deadline',
                    title=f'📅 今日日程提醒（{today.strftime("%m/%d")}）',
                    content=full_msg,
                )
                db.session.add(notif)
                db.session.commit()
            except Exception as e:
                print(f"[deadline_reminder] 写入应用通知失败 user={cfg.user_id}: {e}")

    except Exception as e:
        print(f"[deadline_reminder] 扫描异常: {e}")


# ─────────────────────────────────────────────────────────────────────────────
# 阶段十一：财务定时任务
# ─────────────────────────────────────────────────────────────────────────────

def budget_check():
    from app.models.user_info import FinanceBudget, FinanceRecord, PushConfig, AppNotification
    from app.channels.wecom import send_wecom_message
    from app.extensions import db
    import calendar
    from datetime import date

    try:
        today     = _beijing_now().date()
        first_day = date(today.year, today.month, 1)
        last_day  = date(today.year, today.month, calendar.monthrange(today.year, today.month)[1])
        month_str = today.strftime('%Y年%m月')

        budgets = FinanceBudget.query.filter_by(is_enabled=True).all()
        user_alerts: dict = {}  # user_id → [alert_line, ...]

        for b in budgets:
            spent = abs(sum(
                r.amount
                for r in FinanceRecord.query.filter(
                    FinanceRecord.user_id == b.user_id,
                    FinanceRecord.category == b.category,
                    FinanceRecord.transaction_date >= first_day,
                    FinanceRecord.transaction_date <= last_day,
                    FinanceRecord.amount < 0,
                ).all()
            ))
            ratio = spent / b.monthly_limit if b.monthly_limit else 0
            if ratio >= b.alert_threshold:
                pct = int(ratio * 100)
                line = f"  ⚠️ {b.category} 已用 {pct}%（¥{spent:.0f}/¥{b.monthly_limit:.0f}）"
                user_alerts.setdefault(b.user_id, []).append(line)

        for user_id, alerts in user_alerts.items():
            cfg = PushConfig.query.filter_by(user_id=user_id, is_enabled=True).first()
            msg = f"💰 {month_str}预算预警\n" + "\n".join(alerts)

            if cfg and cfg.channel_user_id:
                try:
                    send_wecom_message(cfg.channel_user_id, msg)
                except Exception as e:
                    print(f"[budget_check] 发送失败 user={user_id}: {e}")

            # 同步写入应用内通知
            try:
                notif = AppNotification(
                    user_id=user_id,
                    type='budget',
                    title=f'💰 {month_str}预算预警',
                    content=msg,
                )
                db.session.add(notif)
                db.session.commit()
            except Exception as e:
                print(f"[budget_check] 写入应用通知失败 user={user_id}: {e}")

    except Exception as e:
        print(f"[budget_check] 扫描异常: {e}")


def monthly_finance_report():
    from app.models.user_info import FinanceRecord, PushConfig, User
    from app.channels.wecom import send_wecom_message
    import calendar
    from datetime import date

    try:
        today = _beijing_now().date()
        # 上月
        if today.month == 1:
            y, m = today.year - 1, 12
        else:
            y, m = today.year, today.month - 1
        first_day = date(y, m, 1)
        last_day  = date(y, m, calendar.monthrange(y, m)[1])
        month_str = f'{y}年{m:02d}月'

        cfgs = PushConfig.query.filter_by(is_enabled=True).all()
        for cfg in cfgs:
            records = FinanceRecord.query.filter(
                FinanceRecord.user_id == cfg.user_id,
                FinanceRecord.transaction_date >= first_day,
                FinanceRecord.transaction_date <= last_day,
            ).all()
            if not records:
                continue

            total_in  = sum(r.amount for r in records if r.amount > 0)
            total_out = abs(sum(r.amount for r in records if r.amount < 0))
            net       = total_in - total_out

            # 支出 TOP3 分类
            cat_map: dict = {}
            for r in records:
                if r.amount < 0:
                    cat_map[r.category] = cat_map.get(r.category, 0) + abs(r.amount)
            top3 = sorted(cat_map.items(), key=lambda x: -x[1])[:3]
            top3_lines = "\n".join(f"  {i+1}. {c}: ¥{v:.0f}" for i, (c, v) in enumerate(top3))

            net_text = f"+{net:.2f}" if net >= 0 else f"{net:.2f}"
            msg = (
                f"📊 {month_str}收支报告\n"
                f"收入 ¥{total_in:.2f}  支出 ¥{total_out:.2f}  结余 {net_text}\n\n"
                f"支出 TOP3：\n{top3_lines}"
            )
            try:
                send_wecom_message(cfg.channel_user_id, msg)
            except Exception as e:
                print(f"[monthly_finance_report] 发送失败 user={cfg.user_id}: {e}")

    except Exception as e:
        print(f"[monthly_finance_report] 扫描异常: {e}")