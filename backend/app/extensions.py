from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from flask_jwt_extended import JWTManager
from flask_cors import CORS
from flask_apscheduler import APScheduler


# 初始化扩展
db = SQLAlchemy()
migrate = Migrate()
jwt = JWTManager()
cors = CORS()
scheduler = APScheduler()

def init_extensions(app):
    """初始化所有扩展"""
    db.init_app(app)
    migrate.init_app(app, db)
    jwt.init_app(app)
    cors.init_app(app)

    from app.models.user_info import TokenBlocklist

    @jwt.token_in_blocklist_loader
    def check_if_token_revoked(jwt_header, jwt_payload):
        jti = jwt_payload["jti"]
        token = db.session.query(TokenBlocklist.id).filter_by(jti=jti).scalar()
        return token is not None

    from app.models.mongodb import mongo_manager
    mongo_manager.init_app(app)

    # 初始化定时任务调度器
    _init_scheduler(app)


def _init_scheduler(app):
    """注册并启动 APScheduler 定时任务。
    debug reloader 下只在 worker 进程启动，避免双重触发。
    """
    import os
    if app.debug and os.environ.get("WERKZEUG_RUN_MAIN") != "true":
        return  # parent reloader 进程不启动 scheduler

    from app.scheduler.jobs import (
        reminder_scan, overdue_scan, deadline_reminder,
        budget_check, monthly_finance_report,
    )

    def _ctx(fn):
        """用真实 app 对象包裹 job，确保在 app context 内运行。"""
        def wrapper():
            with app.app_context():
                fn()
        wrapper.__name__ = fn.__name__
        return wrapper

    app.config.setdefault('SCHEDULER_API_ENABLED', False)

    scheduler.init_app(app)

    scheduler.add_job(
        id='reminder_scan', func=_ctx(reminder_scan),
        trigger='interval', minutes=1, replace_existing=True
    )
    scheduler.add_job(
        id='overdue_scan', func=_ctx(overdue_scan),
        trigger='cron', hour=0, minute=5, replace_existing=True
    )
    scheduler.add_job(
        id='deadline_reminder', func=_ctx(deadline_reminder),
        trigger='cron', hour=8, minute=0, replace_existing=True
    )
    scheduler.add_job(
        id='budget_check', func=_ctx(budget_check),
        trigger='cron', hour=20, minute=0, replace_existing=True
    )
    scheduler.add_job(
        id='monthly_finance_report', func=_ctx(monthly_finance_report),
        trigger='cron', day=1, hour=9, minute=0, replace_existing=True
    )

    scheduler.start()