"""
Fact 相关 ORM 模型（对齐 Holographic store.py 三张表）

facts       ← store.py CREATE TABLE facts
entities    ← store.py CREATE TABLE entities
fact_entities ← store.py CREATE TABLE fact_entities
"""

from app.extensions import db
from datetime import datetime, timedelta


def _beijing_now():
    return datetime.utcnow() + timedelta(hours=8)


class Fact(db.Model):
    """
    结构化事实表。
    每条记录是一个 AI 认为值得长期记忆的独立事实。
    对齐 Hermes Holographic facts 表。
    """
    __tablename__ = 'facts'

    id               = db.Column(db.Integer, primary_key=True)
    user_id          = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    content          = db.Column(db.Text, nullable=False)
    category         = db.Column(db.String(32), default='general')   # user_pref|project|tool|general
    tags             = db.Column(db.String(255), default='')
    trust_score      = db.Column(db.Float, default=0.5)               # 0.0-1.0，反馈训练
    retrieval_count  = db.Column(db.Integer, default=0)
    helpful_count    = db.Column(db.Integer, default=0)
    source           = db.Column(db.String(16), default='manual')     # manual|auto
    created_at       = db.Column(db.DateTime, default=_beijing_now)
    updated_at       = db.Column(db.DateTime, default=_beijing_now, onupdate=_beijing_now)

    user         = db.relationship('User', backref=db.backref('facts', lazy='dynamic'))
    fact_entities = db.relationship('FactEntity', backref='fact',
                                    lazy='dynamic', cascade='all, delete-orphan')

    __table_args__ = (
        db.Index('ix_facts_user_trust',    'user_id', 'trust_score'),
        db.Index('ix_facts_user_category', 'user_id', 'category'),
    )


class Entity(db.Model):
    """
    实体表。从事实内容中自动提取的命名实体（人名、项目名、工具名等）。
    对齐 Hermes Holographic entities 表。
    """
    __tablename__ = 'entities'

    id          = db.Column(db.Integer, primary_key=True)
    user_id     = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    name        = db.Column(db.String(255), nullable=False)
    entity_type = db.Column(db.String(32), default='unknown')
    aliases     = db.Column(db.Text, default='')                  # 逗号分隔别名
    created_at  = db.Column(db.DateTime, default=_beijing_now)

    user          = db.relationship('User', backref=db.backref('entities', lazy='dynamic'))
    fact_entities = db.relationship('FactEntity', backref='entity',
                                    lazy='dynamic', cascade='all, delete-orphan')

    __table_args__ = (
        db.UniqueConstraint('user_id', 'name', name='uq_entities_user_name'),
    )


class FactEntity(db.Model):
    """
    事实-实体多对多关联表。
    对齐 Hermes Holographic fact_entities 表。
    """
    __tablename__ = 'fact_entities'

    fact_id   = db.Column(db.Integer, db.ForeignKey('facts.id',   ondelete='CASCADE'), primary_key=True)
    entity_id = db.Column(db.Integer, db.ForeignKey('entities.id', ondelete='CASCADE'), primary_key=True)
