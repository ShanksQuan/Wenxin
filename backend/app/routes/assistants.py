"""
自定义助手路由。

GET    /api/assistants           列出可用助手（系统预置 + 当前用户自建）
POST   /api/assistants           创建自定义助手
GET    /api/assistants/<id>      获取单个助手详情
PUT    /api/assistants/<id>      修改助手（仅限本人的非系统助手）
DELETE /api/assistants/<id>      删除助手（仅限本人的非系统助手）
POST   /api/assistants/<id>/default  设为默认助手
"""

from __future__ import annotations

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from app.extensions import db
from app.models.user_info import Assistant, beijing_time

assistants_bp = Blueprint("assistants", __name__)


# ---------------------------------------------------------------------------
# 系统预置助手种子数据
# ---------------------------------------------------------------------------

_SYSTEM_ASSISTANTS = [
    {
        "name": "问心助手",
        "avatar": "",
        "description": "通用智能助手，具备全部能力：日程管理、财务记录、知识库、任务追踪。",
        "system_prompt": None,          # 使用全局默认 prompt
        "enabled_skill_ids": None,      # 全量技能
        "is_default": True,
    },
    {
        "name": "日程秘书",
        "avatar": "",
        "description": "专注日程与任务管理，帮你高效规划时间。",
        "system_prompt": (
            "你是一位专业的日程秘书，专注于帮用户管理时间、安排任务和追踪 deadline。\n"
            "每次对话你都会：\n"
            "1. 主动询问是否有新任务需要安排\n"
            "2. 提醒近期临近 deadline 的事项\n"
            "3. 冲突时给出调整建议\n"
            "回复简洁，优先用列表和时间线呈现信息。"
        ),
        "enabled_skill_ids": None,      # 全量技能（日程类工具）
        "is_default": False,
    },
    {
        "name": "财务管家",
        "avatar": "",
        "description": "专注收支记录与财务分析，帮你掌握每一笔钱的去向。",
        "system_prompt": (
            "你是一位严谨的财务管家，专注于帮用户记录收支、分析消费习惯。\n"
            "核心职责：\n"
            "1. 识别对话中的财务信息并立即记录\n"
            "2. 主动询问缺少的财务细节（金额、日期、类别）\n"
            "3. 定期提供收支摘要（用户查询时）\n"
            "收入用正数，支出用负数，始终明确金额单位（元）。"
        ),
        "enabled_skill_ids": None,
        "is_default": False,
    },
]


def seed_system_assistants() -> None:
    """应用启动时补充写入系统预置助手（增量，已存在则跳过）。"""
    try:
        added = 0
        for data in _SYSTEM_ASSISTANTS:
            if Assistant.query.filter_by(name=data["name"], is_system=True).first():
                continue
            assistant = Assistant(
                user_id=None,
                name=data["name"],
                avatar=data.get("avatar", ""),
                description=data.get("description", ""),
                system_prompt=data.get("system_prompt"),
                enabled_skill_ids=data.get("enabled_skill_ids"),
                is_default=data.get("is_default", False),
                is_system=True,
            )
            db.session.add(assistant)
            added += 1
        if added:
            db.session.commit()
            print(f"[seed_system_assistants] 新增 {added} 个系统助手")
    except Exception as e:
        print(f"[seed_system_assistants] 初始化失败: {e}")


# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------

def _assistant_dict(a: Assistant) -> dict:
    return {
        "id": a.id,
        "name": a.name,
        "avatar": a.avatar or "",
        "description": a.description or "",
        "system_prompt": a.system_prompt,
        "enabled_skill_ids": a.enabled_skill_ids,
        "model_provider": a.model_provider,
        "is_default": a.is_default,
        "is_system": a.is_system,
        "user_id": a.user_id,
        "created_at": a.created_at.isoformat() if a.created_at else None,
        "updated_at": a.updated_at.isoformat() if a.updated_at else None,
    }


def _get_assistant_or_404(assistant_id: int, user_id: int):
    """返回助手对象，不存在或无权限则返回 (None, error_response)。"""
    a = Assistant.query.get(assistant_id)
    if not a:
        return None, (jsonify({"error": "助手不存在"}), 404)
    # 系统助手所有人可读，用户自建的只有本人可读
    if a.user_id is not None and a.user_id != user_id:
        return None, (jsonify({"error": "无权访问"}), 403)
    return a, None


# ---------------------------------------------------------------------------
# 路由
# ---------------------------------------------------------------------------

@assistants_bp.route("", methods=["GET"])
@jwt_required()
def list_assistants():
    """列出系统助手 + 当前用户自建助手。"""
    user_id = int(get_jwt_identity())
    assistants = Assistant.query.filter(
        db.or_(Assistant.user_id == None, Assistant.user_id == user_id)
    ).order_by(Assistant.is_system.desc(), Assistant.created_at.asc()).all()
    return jsonify([_assistant_dict(a) for a in assistants]), 200


@assistants_bp.route("", methods=["POST"])
@jwt_required()
def create_assistant():
    """创建自定义助手。"""
    user_id = int(get_jwt_identity())
    data = request.get_json() or {}

    name = (data.get("name") or "").strip()
    if not name:
        return jsonify({"error": "助手名称不能为空"}), 400

    assistant = Assistant(
        user_id=user_id,
        name=name,
        avatar=data.get("avatar", ""),
        description=data.get("description", ""),
        system_prompt=data.get("system_prompt"),
        enabled_skill_ids=data.get("enabled_skill_ids"),
        model_provider=data.get("model_provider"),
        is_default=False,
        is_system=False,
    )
    db.session.add(assistant)
    db.session.commit()
    return jsonify(_assistant_dict(assistant)), 201


@assistants_bp.route("/<int:assistant_id>", methods=["GET"])
@jwt_required()
def get_assistant(assistant_id: int):
    user_id = int(get_jwt_identity())
    a, err = _get_assistant_or_404(assistant_id, user_id)
    if err:
        return err
    return jsonify(_assistant_dict(a)), 200


@assistants_bp.route("/<int:assistant_id>", methods=["PUT"])
@jwt_required()
def update_assistant(assistant_id: int):
    """修改助手（仅限本人的非系统助手）。"""
    user_id = int(get_jwt_identity())
    a, err = _get_assistant_or_404(assistant_id, user_id)
    if err:
        return err
    if a.is_system:
        return jsonify({"error": "系统预置助手不可修改"}), 403
    if a.user_id != user_id:
        return jsonify({"error": "无权修改"}), 403

    data = request.get_json() or {}
    for field in ("name", "avatar", "description", "system_prompt",
                  "enabled_skill_ids", "model_provider"):
        if field in data:
            setattr(a, field, data[field])
    a.updated_at = beijing_time()
    db.session.commit()
    return jsonify(_assistant_dict(a)), 200


@assistants_bp.route("/<int:assistant_id>", methods=["DELETE"])
@jwt_required()
def delete_assistant(assistant_id: int):
    """删除助手（仅限本人的非系统助手）。"""
    user_id = int(get_jwt_identity())
    a, err = _get_assistant_or_404(assistant_id, user_id)
    if err:
        return err
    if a.is_system:
        return jsonify({"error": "系统预置助手不可删除"}), 403
    if a.user_id != user_id:
        return jsonify({"error": "无权删除"}), 403

    db.session.delete(a)
    db.session.commit()
    return jsonify({"message": f"助手「{a.name}」已删除"}), 200


@assistants_bp.route("/<int:assistant_id>/default", methods=["POST"])
@jwt_required()
def set_default_assistant(assistant_id: int):
    """将指定助手设为当前用户的默认助手。"""
    user_id = int(get_jwt_identity())
    a, err = _get_assistant_or_404(assistant_id, user_id)
    if err:
        return err

    # 清除当前用户其他自建助手的 is_default
    Assistant.query.filter_by(user_id=user_id, is_default=True).update({"is_default": False})
    a.is_default = True
    db.session.commit()
    return jsonify({"message": f"已将「{a.name}」设为默认助手"}), 200
