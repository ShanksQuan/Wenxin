# Flask 后端示例代码
from flask import Blueprint, request, jsonify
from app.models.mongodb import mongo_manager
from datetime import datetime

chart_bp = Blueprint('chart', __name__, url_prefix='/api/chart')

@chart_bp.post('/data')
def save_chart_data():
    """保存自定义图表数据"""
    data = request.json
    # 必要参数校验
    required = ['user_id', 'category', 'metric', 'data']
    if not all(k in data for k in required):
        return jsonify({"code": 400, "message": "缺少必要参数"}), 400
    
    # 存储到MongoDB
    doc = {
        **data,
        "created_at": datetime.utcnow(),
        "updated_at": datetime.utcnow()
    }
    mongo_manager.db.chart_data.insert_one(doc)
    return jsonify({"code": 0, "message": "保存成功"})

@chart_bp.get('/data')
def get_chart_data():
    """获取图表数据（支持多条件筛选）"""
    user_id = request.args.get('user_id')
    category = request.args.get('category')  # 如 "study"
    start_date = request.args.get('start_date')
    end_date = request.args.get('end_date')
    
    # 构建查询条件
    query = {"user_id": user_id}
    if category:
        query["category"] = category
    if start_date and end_date:
        query["created_at"] = {
            "$gte": datetime.fromisoformat(start_date),
            "$lte": datetime.fromisoformat(end_date)
        }
    
    # 查询数据并返回
    data = list(mongo_manager.db.chart_data.find(query, {"_id": 0}))
    return jsonify({"code": 0, "data": data})