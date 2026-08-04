import os
from dotenv import load_dotenv

# 加载环境变量
load_dotenv()

class Config:
    """基础配置类"""
    SECRET_KEY = os.getenv('SECRET_KEY')
    SQLALCHEMY_DATABASE_URI = os.getenv('DATABASE_URI')
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    JWT_SECRET_KEY = os.getenv('SECRET_KEY')
    JWT_ACCESS_TOKEN_EXPIRES = int(os.getenv('JWT_EXPIRATION_DELTA', 86400))
    
     # JWT黑名单配置
    JWT_BLACKLIST_ENABLED = True
    JWT_BLACKLIST_TOKEN_CHECKS = ['access']
    
    # 服务配置
    VECTOR_DB_URL = os.getenv('VECTOR_DB_URL')

    # MiniMax 配置（主力 AI）
    MINIMAX_API_KEY = os.getenv('MINIMAX_API_KEY')
    MINIMAX_GROUP_ID = os.getenv('MINIMAX_GROUP_ID')
    MINIMAX_MODEL = os.getenv('MINIMAX_MODEL', 'MiniMax-M2.5')
    MODEL_PROVIDER = os.getenv('MODEL_PROVIDER', 'minimax')

    # DashScope 配置（仅图片识别）
    DASHSCOPE_API_KEY = os.getenv('DASHSCOPE_API_KEY')

    SPEECH_API_KEY = os.getenv('SPEECH_RECOGNITION_API_KEY')
    OCR_API_KEY = os.getenv('OCR_API_KEY')
    
    # 安全配置
    ENCRYPTION_KEY = os.getenv('ENCRYPTION_KEY')

    # 文件上传配置
    UPLOAD_FOLDER = os.getenv('UPLOAD_FOLDER', 'uploads')

    #MongoDB配置
    MONGO_URI = os.getenv('MONGODB_URI')

    # 企业微信配置（Webhook 模式）
    WECOM_CORPID = os.getenv('WECOM_CORPID')
    WECOM_CORPSECRET = os.getenv('WECOM_CORPSECRET')
    WECOM_AGENT_ID = os.getenv('WECOM_AGENT_ID')
    WECOM_TOKEN = os.getenv('WECOM_TOKEN')
    WECOM_ENCODING_AES_KEY = os.getenv('WECOM_ENCODING_AES_KEY')


class DevelopmentConfig(Config):
    """开发环境配置"""
    DEBUG = True

class ProductionConfig(Config):
    """生产环境配置"""
    DEBUG = False

# 配置映射
config = {
    'development': DevelopmentConfig,
    'production': ProductionConfig,
    'default': DevelopmentConfig
}