from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.models.mongodb import mongo_manager
from app.utils.ai_process import _exec_query_finance_summary, _exec_manage_finance
from datetime import datetime

chart_bp = Blueprint('chart', __name__, url_prefix='/api/chart')


@chart_bp.post('/data')
@jwt_required()
def save_chart_data():
    """保存自定义图表数据（MongoDB）"""
    user_id = str(get_jwt_identity())
    data = request.json or {}
    required = ['category', 'metric', 'data']
    if not all(k in data for k in required):
        return jsonify({"code": 400, "message": "缺少必要参数"}), 400

    doc = {
        **{k: v for k, v in data.items() if k != 'user_id'},
        "user_id": user_id,
        "created_at": datetime.utcnow(),
        "updated_at": datetime.utcnow(),
    }
    mongo_manager.db.chart_data.insert_one(doc)
    return jsonify({"code": 0, "message": "保存成功"})


@chart_bp.get('/data')
@jwt_required()
def get_chart_data():
    """获取图表数据（支持多条件筛选）"""
    user_id = str(get_jwt_identity())
    category   = request.args.get('category')
    start_date = request.args.get('start_date')
    end_date   = request.args.get('end_date')

    query = {"user_id": user_id}
    if category:
        query["category"] = category
    if start_date and end_date:
        query["created_at"] = {
            "$gte": datetime.fromisoformat(start_date),
            "$lte": datetime.fromisoformat(end_date),
        }

    data = list(mongo_manager.db.chart_data.find(query, {"_id": 0}))
    return jsonify({"code": 0, "data": data})


# ─────────────────────────────────────────────────────────────────────────────
# 财务图表接口（阶段十一）
# ─────────────────────────────────────────────────────────────────────────────

@chart_bp.get('/finance/summary')
@jwt_required()
def finance_summary():
    """
    获取财务汇总数据。
    Query params:
      view: pie | bar | list | budget （必填）
      month: YYYY-MM （可选，默认本月）
      category: 分类筛选（可选）
    """
    user_id = int(get_jwt_identity())
    args = {
        'view':     request.args.get('view', 'pie'),
        'month':    request.args.get('month'),
        'category': request.args.get('category'),
    }
    result = _exec_query_finance_summary(user_id, args)
    if not result.get('success'):
        return jsonify({"code": 500, "message": result.get('error', '查询失败')}), 500
    return jsonify({"code": 0, "data": result})


@chart_bp.get('/finance/records')
@jwt_required()
def finance_records():
    """获取财务流水列表"""
    user_id = int(get_jwt_identity())
    result = _exec_manage_finance(user_id, {'action': 'get_records'})
    return jsonify({"code": 0, "data": result.get('records', [])})


@chart_bp.delete('/finance/records/<int:record_id>')
@jwt_required()
def delete_finance_record(record_id: int):
    """删除一条财务流水"""
    user_id = int(get_jwt_identity())
    result = _exec_manage_finance(user_id, {'action': 'delete_record', 'record_id': record_id})
    if not result.get('success'):
        return jsonify({"code": 400, "message": result.get('error')}), 400
    return jsonify({"code": 0, "message": result.get('message')})


@chart_bp.get('/finance/accounts')
@jwt_required()
def finance_accounts():
    """获取账户列表"""
    user_id = int(get_jwt_identity())
    result = _exec_manage_finance(user_id, {'action': 'get_accounts'})
    return jsonify({"code": 0, "data": result.get('accounts', [])})


@chart_bp.get('/finance/goals')
@jwt_required()
def finance_goals():
    """获取财务目标列表"""
    user_id = int(get_jwt_identity())
    result = _exec_manage_finance(user_id, {'action': 'get_goals'})
    return jsonify({"code": 0, "data": result.get('goals', [])})
