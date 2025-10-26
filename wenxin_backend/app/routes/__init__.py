from app.routes.auth import auth_bp
from app.routes.process import process_bp
from app.routes.conversation import conversation_bp
from app.routes.chart import chart_bp
from app.api.test import test_bp
def register_routes(app):
    """注册所有路由蓝图"""
    app.register_blueprint(auth_bp, url_prefix='/api/auth')
    app.register_blueprint(process_bp, url_prefix='/api/process')
    app.register_blueprint(conversation_bp, url_prefix='/api/conversation')
    app.register_blueprint(chart_bp)
    app.register_blueprint(test_bp, url_prefix='/api/test')