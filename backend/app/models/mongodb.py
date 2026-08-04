from pymongo import MongoClient
from flask import current_app
import gridfs
from datetime import datetime
import os
# MongoDB连接类
class MongoDBManager:
    def __init__(self):
        self.client = None
        self.db = None
        self.fs = None
    
    def init_app(self, app):
        mongo_uri = os.getenv('MONGODB_URI')
        # 提供默认数据库名称'wenxin_knowledge'
        self.client = MongoClient(mongo_uri)
        # 先获取默认数据库，如果为None则使用指定数据库
        default_db = self.client.get_default_database()
        self.db = default_db if default_db is not None else self.client['wenxin_knowledge']
        self.fs = gridfs.GridFS(self.db)
    
    def get_user_knowledge_collection(self, user_id):
        """获取用户专属知识库集合"""
        return self.db[f'user_{user_id}_knowledge']
    
    def store_knowledge_item(self, user_id, item, metadata=None):
        """存储知识项到用户知识库"""
        collection = self.get_user_knowledge_collection(user_id)
        document = {
            'content': item['content'],
            'title': item.get('title', ''),
            'category': item.get('category', 'general'),
            'created_at': datetime.utcnow(),
            'updated_at': datetime.utcnow()
        }
        if metadata:
            document['metadata'] = metadata
        return collection.insert_one(document).inserted_id
    
    def search_knowledge(self, user_id, query, limit=5):
        """搜索用户知识库"""
        collection = self.get_user_knowledge_collection(user_id)
        # 创建文本索引（如果不存在）
        if not collection.index_information().get('content_text'):
            collection.create_index([('content', 'text'), ('title', 'text')])
        
        results = collection.find({
            '$text': {'$search': query}
        }).limit(limit)
        return list(results)
    
    def update_knowledge_item(self, user_id, item_id, updates):
        """更新知识项"""
        collection = self.get_user_knowledge_collection(user_id)
        updates['updated_at'] = datetime.utcnow()
        return collection.update_one({'_id': item_id}, {'$set': updates})

# 初始化MongoDB管理器
mongo_manager = MongoDBManager()