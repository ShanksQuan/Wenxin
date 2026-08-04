from flask import Flask
from app.config import Config
from flask import Flask
from app.config import config
from app.extensions import init_extensions, db
from app.routes import register_routes

def create_app(config_name='default'):
    """应用工厂函数"""
    app = Flask(__name__)
    app.config.from_object(config[config_name])
    
    # 初始化扩展
    init_extensions(app)
    
    # 注册路由
    register_routes(app)
    
    # 创建数据库表
    with app.app_context():
        from app.models import User, UserInfo, TokenBlocklist, WeeklyTask, WeeklySchedule, WeeklyNotification, Message, Conversation, Task, Schedule, PushConfig, Skill, Workflow, WorkflowStep, AppNotification, MessageReaction
        from app.models.user_info import Assistant, FinanceAccount, FinanceRecord, FinanceBudget, FinanceGoal
        from app.models.fact import Fact, Entity, FactEntity
        try:
            db.create_all()
        except Exception:
            pass

        # 自动初始化内置技能种子数据
        from app.utils.ai_process import seed_builtin_skills
        seed_builtin_skills()

        # 自动初始化系统预置助手
        from app.routes.assistants import seed_system_assistants
        seed_system_assistants()

    return app