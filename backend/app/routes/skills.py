from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.models.user_info import Skill, Workflow, WorkflowStep
from app.extensions import db
from app.utils.ai_process import invalidate_tools_cache

skills_bp = Blueprint('skills', __name__)


# ============================================================
# Skills
# ============================================================

@skills_bp.route('/api/skills', methods=['GET'])
@jwt_required()
def get_skills():
    skills = Skill.query.order_by(Skill.is_system.desc(), Skill.created_at.asc()).all()
    return jsonify({'skills': [_skill_to_dict(s) for s in skills]})


@skills_bp.route('/api/skills', methods=['POST'])
@jwt_required()
def create_skill():
    data = request.get_json() or {}

    name = data.get('name', '').strip()
    if not name:
        return jsonify({'error': 'name 不能为空'}), 400

    if Skill.query.filter_by(name=name).first():
        return jsonify({'error': f'技能名 "{name}" 已存在'}), 409

    executor_type = data.get('executor_type', 'http')
    if executor_type not in ('builtin', 'http', 'workflow'):
        return jsonify({'error': 'executor_type 必须为 builtin | http | workflow'}), 400

    skill = Skill(
        name=name,
        display_name=data.get('display_name', name),
        description=data.get('description', ''),
        parameters_schema=data.get('parameters_schema'),
        executor_type=executor_type,
        executor_ref=data.get('executor_ref'),
        is_enabled=data.get('is_enabled', True),
        is_system=False,
        category=data.get('category', 'custom')
    )
    db.session.add(skill)
    db.session.flush()

    # 如果是 workflow 类型，同时创建 workflow 和 steps
    if executor_type == 'workflow' and data.get('workflow'):
        wf_data = data['workflow']
        workflow = Workflow(
            skill_id=skill.id,
            name=wf_data.get('name', name),
            description=wf_data.get('description', '')
        )
        db.session.add(workflow)
        db.session.flush()

        for i, step_data in enumerate(wf_data.get('steps', []), start=1):
            step = WorkflowStep(
                workflow_id=workflow.id,
                step_order=i,
                step_type=step_data.get('step_type', 'ai'),
                config=step_data.get('config', {})
            )
            db.session.add(step)

        skill.executor_ref = str(workflow.id)

    db.session.commit()
    invalidate_tools_cache()
    return jsonify(_skill_to_dict(skill)), 201


@skills_bp.route('/api/skills/<int:skill_id>', methods=['PUT'])
@jwt_required()
def update_skill(skill_id):
    skill = Skill.query.get_or_404(skill_id)
    data = request.get_json() or {}

    for field in ('display_name', 'description', 'parameters_schema',
                  'executor_ref', 'is_enabled', 'category'):
        if field in data:
            setattr(skill, field, data[field])

    db.session.commit()
    invalidate_tools_cache()
    return jsonify(_skill_to_dict(skill))


@skills_bp.route('/api/skills/<int:skill_id>', methods=['DELETE'])
@jwt_required()
def delete_skill(skill_id):
    skill = Skill.query.get_or_404(skill_id)
    if skill.is_system:
        return jsonify({'error': '系统内置技能不可删除'}), 403

    db.session.delete(skill)
    db.session.commit()
    invalidate_tools_cache()
    return jsonify({'message': f'技能"{skill.name}"已删除'})


# ============================================================
# Workflows
# ============================================================

@skills_bp.route('/api/workflows/<int:workflow_id>', methods=['GET'])
@jwt_required()
def get_workflow(workflow_id):
    workflow = Workflow.query.get_or_404(workflow_id)
    return jsonify(_workflow_to_dict(workflow))


@skills_bp.route('/api/workflows', methods=['POST'])
@jwt_required()
def create_workflow():
    """为已有的 workflow 类型 skill 创建或替换工作流定义"""
    data = request.get_json() or {}

    skill_id = data.get('skill_id')
    if not skill_id:
        return jsonify({'error': '缺少 skill_id'}), 400

    skill = Skill.query.get_or_404(skill_id)
    if skill.executor_type != 'workflow':
        return jsonify({'error': '该技能不是 workflow 类型'}), 400

    # 删除旧的工作流（cascade 会删 steps）
    if skill.workflow:
        db.session.delete(skill.workflow)
        db.session.flush()

    workflow = Workflow(
        skill_id=skill.id,
        name=data.get('name', skill.name),
        description=data.get('description', '')
    )
    db.session.add(workflow)
    db.session.flush()

    for i, step_data in enumerate(data.get('steps', []), start=1):
        step = WorkflowStep(
            workflow_id=workflow.id,
            step_order=i,
            step_type=step_data.get('step_type', 'ai'),
            config=step_data.get('config', {})
        )
        db.session.add(step)

    skill.executor_ref = str(workflow.id)
    db.session.commit()
    invalidate_tools_cache()
    return jsonify(_workflow_to_dict(workflow)), 201


@skills_bp.route('/api/workflows/<int:workflow_id>', methods=['PUT'])
@jwt_required()
def update_workflow(workflow_id):
    """整体替换工作流步骤"""
    workflow = Workflow.query.get_or_404(workflow_id)
    data = request.get_json() or {}

    if 'name' in data:
        workflow.name = data['name']
    if 'description' in data:
        workflow.description = data['description']

    if 'steps' in data:
        # 删除旧步骤，重新写入
        WorkflowStep.query.filter_by(workflow_id=workflow.id).delete()
        for i, step_data in enumerate(data['steps'], start=1):
            step = WorkflowStep(
                workflow_id=workflow.id,
                step_order=i,
                step_type=step_data.get('step_type', 'ai'),
                config=step_data.get('config', {})
            )
            db.session.add(step)

    db.session.commit()
    invalidate_tools_cache()
    return jsonify(_workflow_to_dict(workflow))


@skills_bp.route('/api/workflows/<int:workflow_id>', methods=['DELETE'])
@jwt_required()
def delete_workflow(workflow_id):
    workflow = Workflow.query.get_or_404(workflow_id)
    skill = workflow.skill
    db.session.delete(workflow)
    if skill:
        skill.executor_ref = None
    db.session.commit()
    invalidate_tools_cache()
    return jsonify({'message': f'工作流"{workflow.name}"已删除'})


# ============================================================
# Serializers
# ============================================================

def _skill_to_dict(s):
    result = {
        'id': s.id,
        'name': s.name,
        'display_name': s.display_name,
        'description': s.description,
        'parameters_schema': s.parameters_schema,
        'executor_type': s.executor_type,
        'executor_ref': s.executor_ref,
        'is_enabled': s.is_enabled,
        'is_system': s.is_system,
        'category': s.category,
        'created_at': s.created_at.strftime('%Y-%m-%d %H:%M') if s.created_at else None,
    }
    if s.executor_type == 'workflow' and s.workflow:
        result['workflow'] = _workflow_to_dict(s.workflow)
    return result


def _workflow_to_dict(w):
    return {
        'id': w.id,
        'skill_id': w.skill_id,
        'name': w.name,
        'description': w.description,
        'steps': [
            {
                'id': step.id,
                'step_order': step.step_order,
                'step_type': step.step_type,
                'config': step.config
            }
            for step in w.steps
        ]
    }
