from app.routes.auth import auth_bp
from app.routes.process import process_bp
from app.routes.conversation import conversation_bp
from app.routes.chart import chart_bp
from app.routes.weekly import weekly_bp
from app.routes.wecom import wecom_bp
from app.routes.tasks import tasks_bp
from app.routes.skills import skills_bp
from app.routes.assistants import assistants_bp
from app.routes.notifications import notifications_bp
from app.api.test import test_bp

def register_routes(app):
    """注册所有路由蓝图"""
    app.register_blueprint(auth_bp, url_prefix='/api/auth')
    app.register_blueprint(process_bp, url_prefix='/api/process')
    app.register_blueprint(conversation_bp, url_prefix='/api/conversation')
    app.register_blueprint(chart_bp)
    app.register_blueprint(weekly_bp)
    app.register_blueprint(wecom_bp)
    app.register_blueprint(tasks_bp)
    app.register_blueprint(skills_bp)
    app.register_blueprint(assistants_bp, url_prefix='/api/assistants')
    app.register_blueprint(notifications_bp, url_prefix='/api/notifications')
    app.register_blueprint(test_bp, url_prefix='/api/test')