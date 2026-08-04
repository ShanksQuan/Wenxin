from app.extensions import db
from datetime import datetime,timedelta
from werkzeug.security import generate_password_hash

#获取北京时间
def beijing_time():
    return datetime.utcnow() + timedelta(hours=8)

# 对话模型（管理单个对话）
class Conversation(db.Model):
    """对话模型（包含多个UserInfo信息项）"""
    __tablename__ = 'conversations'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)  # 关联用户
    assistant_id = db.Column(db.Integer, db.ForeignKey('assistants.id'), nullable=True)  # 关联助手
    title = db.Column(db.String(255), nullable=False)  # 对话标题（取自首次上传内容）
    created_at = db.Column(db.DateTime, default=beijing_time)  # 对话创建时间（北京时间）
    updated_at = db.Column(db.DateTime, onupdate=beijing_time)  # 最后更新时间

    last_read_message_id = db.Column(db.Integer, nullable=True)  # 最后一条已读消息 ID

    # 关联该对话下的所有信息项
    info_items = db.relationship('UserInfo', backref='conversation', lazy='dynamic', cascade='all, delete-orphan')



class User(db.Model):
    """用户模型"""
    __tablename__ = 'users'
    
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(128), nullable=False)
    created_at = db.Column(db.DateTime, default=beijing_time)
    
    # 新增个人资料字段
    avatar = db.Column(db.String(255), default='default_avatar.png')
    bio = db.Column(db.Text, default='')
    nickname = db.Column(db.String(64), default='')
    updated_at = db.Column(db.DateTime, default=beijing_time, onupdate=beijing_time)
    wecom_userid = db.Column(db.String(64), unique=True, nullable=True)   # 企业微信用户ID
    feishu_open_id = db.Column(db.String(64), unique=True, nullable=True)  # 飞书 open_id
    
    # 关联用户信息
    user_infos = db.relationship('UserInfo', backref='owner', lazy='dynamic')
    
    def set_password(self, password):
        """设置密码哈希"""
        self.password_hash = generate_password_hash(password)
        
    def update_profile(self, **kwargs):
        """更新用户资料"""
        for key, value in kwargs.items():
            if hasattr(self, key) and key not in ['id', 'password_hash', 'created_at']:
                setattr(self, key, value)
        self.updated_at = beijing_time()

class UserInfo(db.Model):
    """用户信息模型"""
    __tablename__ = 'user_infos'
    
    # 新增：关联对话的外键
    conversation_id = db.Column(db.Integer, db.ForeignKey('conversations.id'), nullable=True)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    info_type = db.Column(db.String(32), nullable=False)  # text, image, voice
    content = db.Column(db.Text)  # 文本内容或文件路径
    metadata_info = db.Column(db.JSON)  # 元数据
    vector_id = db.Column(db.String(64))  # 向量数据库ID
    category = db.Column(db.String(32), default='temporary')  # 分类: temporary, meeting, work, finance
    title = db.Column(db.String(255))  # 提取的信息标题
    description = db.Column(db.Text)  # 提取的信息详细描述
    due_time = db.Column(db.DateTime)  # 待办时间，从信息中解析出的具体时间
    amount = db.Column(db.Float)  # 金额，用于财务数据
    created_at = db.Column(db.DateTime, default=beijing_time)
    updated_at = db.Column(db.DateTime, onupdate=beijing_time)

class TokenBlocklist(db.Model):
    """Token黑名单模型"""
    __tablename__ = 'token_blocklist'
    
    id = db.Column(db.Integer, primary_key=True)
    jti = db.Column(db.String(36), nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=beijing_time, nullable=False)


class Message(db.Model):
    """对话消息模型（用户与智能体的交互内容）"""
    __tablename__ = 'messages'
    
    id = db.Column(db.Integer, primary_key=True)
    conversation_id = db.Column(db.Integer, db.ForeignKey('conversations.id'), nullable=False)  # 关联对话
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)  # 关联用户
    role = db.Column(db.String(10), nullable=False)  # 角色：user/assistant
    content = db.Column(db.Text, nullable=False)  # 消息内容
    created_at = db.Column(db.DateTime, default=beijing_time)  # 消息时间
    
    # 关联关系
    conversation = db.relationship('Conversation', backref=db.backref('messages', lazy='dynamic', cascade='all, delete-orphan'))


class WeeklyTask(db.Model):
    """周表任务模型"""
    __tablename__ = 'weekly_tasks'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)  # 关联用户
    title = db.Column(db.String(255), nullable=False)  # 任务标题
    color = db.Column(db.String(32), default='#EAD7FF')  # 任务颜色
    created_at = db.Column(db.DateTime, default=beijing_time)
    updated_at = db.Column(db.DateTime, onupdate=beijing_time)
    
    # 关联关系
    user = db.relationship('User', backref=db.backref('weekly_tasks', lazy='dynamic'))


class WeeklySchedule(db.Model):
    """周表日程模型"""
    __tablename__ = 'weekly_schedules'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)  # 关联用户
    task_id = db.Column(db.Integer, db.ForeignKey('weekly_tasks.id'), nullable=True)  # 关联任务
    day_index = db.Column(db.Integer, nullable=False)  # 星期几（0-6，0为周一）
    slot_index = db.Column(db.Integer, nullable=False)  # 时间槽索引
    completed = db.Column(db.Boolean, default=False)  # 完成状态
    created_at = db.Column(db.DateTime, default=beijing_time)
    updated_at = db.Column(db.DateTime, onupdate=beijing_time)
    
    # 关联关系
    user = db.relationship('User', backref=db.backref('weekly_schedules', lazy='dynamic'))
    task = db.relationship('WeeklyTask', backref=db.backref('schedules', lazy='dynamic'))


class WeeklyNotification(db.Model):
    """周表通知模型"""
    __tablename__ = 'weekly_notifications'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)  # 关联用户
    title = db.Column(db.String(255), nullable=False)  # 通知标题
    content = db.Column(db.Text, nullable=False)  # 通知内容
    time = db.Column(db.DateTime, default=beijing_time)  # 通知时间
    unread = db.Column(db.Boolean, default=True)  # 未读状态
    pinned = db.Column(db.Boolean, default=False)  # 置顶状态
    created_at = db.Column(db.DateTime, default=beijing_time)
    
    # 关联关系
    user = db.relationship('User', backref=db.backref('weekly_notifications', lazy='dynamic'))


class Task(db.Model):
    """任务总表（长期任务管理，支持 deadline、优先级、重复规则）"""
    __tablename__ = 'tasks'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    title = db.Column(db.String(255), nullable=False)
    description = db.Column(db.Text)
    category = db.Column(db.String(32), default='work')  # work/personal/study/health/finance
    priority = db.Column(db.SmallInteger, default=2)     # 1=低 2=中 3=高 4=紧急
    status = db.Column(db.String(16), default='todo')    # todo/in_progress/done/cancelled
    deadline = db.Column(db.DateTime)
    estimated_minutes = db.Column(db.Integer)
    is_recurring = db.Column(db.Boolean, default=False)
    recur_rule = db.Column(db.JSON)   # {"type": "daily"} / {"type": "weekly", "weekdays": [0,2,4]} / {"type": "monthly", "day": 1}
    recur_end_date = db.Column(db.Date)
    created_at = db.Column(db.DateTime, default=beijing_time)
    updated_at = db.Column(db.DateTime, default=beijing_time, onupdate=beijing_time)

    user = db.relationship('User', backref=db.backref('tasks', lazy='dynamic'))
    schedules = db.relationship('Schedule', backref='task', lazy='dynamic', cascade='all, delete-orphan')


class Schedule(db.Model):
    """日程表（绑定具体日期，支持关联任务或独立日程块）"""
    __tablename__ = 'schedules'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    task_id = db.Column(db.Integer, db.ForeignKey('tasks.id'), nullable=True)
    title = db.Column(db.String(255))           # 无关联任务时用
    actual_date = db.Column(db.Date, nullable=False)   # 具体日期，替代 day_index
    slot_index = db.Column(db.Integer)          # 时间槽(0-18)，兼容现有周表
    start_time = db.Column(db.Time)             # 精确开始时间（可选）
    end_time = db.Column(db.Time)               # 精确结束时间（可选）
    completed = db.Column(db.Boolean, default=False)
    color = db.Column(db.String(32), default='#EAD7FF')
    reminded = db.Column(db.Boolean, default=False)    # 是否已推送提醒
    created_at = db.Column(db.DateTime, default=beijing_time)

    user = db.relationship('User', backref=db.backref('schedules', lazy='dynamic'))


class PushConfig(db.Model):
    """推送配置表"""
    __tablename__ = 'push_configs'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, unique=True)
    channel = db.Column(db.String(32), default='wecom')   # wecom/http_webhook
    channel_user_id = db.Column(db.String(64))            # 企业微信 userid
    reminder_advance_minutes = db.Column(db.Integer, default=30)
    is_enabled = db.Column(db.Boolean, default=True)

    user = db.relationship('User', backref=db.backref('push_config', uselist=False))


class Skill(db.Model):
    """技能定义表"""
    __tablename__ = 'skills'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(64), unique=True, nullable=False)       # Function Calling 的 name
    display_name = db.Column(db.String(64), nullable=False)            # 前端展示名
    description = db.Column(db.Text, nullable=False)                   # 给 AI 看的描述
    parameters_schema = db.Column(db.JSON)                             # OpenAI Function Calling 参数格式
    executor_type = db.Column(db.String(16), nullable=False)           # builtin | http | workflow
    executor_ref = db.Column(db.String(255))                           # 函数名 / URL / workflow_id
    is_enabled = db.Column(db.Boolean, default=True)
    is_system = db.Column(db.Boolean, default=False)                   # 系统预置，不可删除
    category = db.Column(db.String(32), default='productivity')        # productivity/finance/communication/custom
    created_at = db.Column(db.DateTime, default=beijing_time)

    workflow = db.relationship('Workflow', backref='skill', uselist=False, cascade='all, delete-orphan')


class Workflow(db.Model):
    """工作流定义表"""
    __tablename__ = 'workflows'

    id = db.Column(db.Integer, primary_key=True)
    skill_id = db.Column(db.Integer, db.ForeignKey('skills.id'), nullable=False)
    name = db.Column(db.String(64), nullable=False)
    description = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=beijing_time)

    steps = db.relationship('WorkflowStep', backref='workflow', lazy='dynamic',
                            cascade='all, delete-orphan', order_by='WorkflowStep.step_order')


class WorkflowStep(db.Model):
    """工作流步骤表"""
    __tablename__ = 'workflow_steps'

    id = db.Column(db.Integer, primary_key=True)
    workflow_id = db.Column(db.Integer, db.ForeignKey('workflows.id'), nullable=False)
    step_order = db.Column(db.Integer, nullable=False)                 # 执行顺序，从 1 开始
    step_type = db.Column(db.String(16), nullable=False)               # ai | tool | http
    config = db.Column(db.JSON, nullable=False)
    # ai:   { "prompt": "根据{input}起草合同" }
    # tool: { "tool_name": "add_task", "args": {} }
    # http: { "url": "...", "method": "POST", "headers": {} }


class UserMemory(db.Model):
    """每用户的持久记忆，仿照 Hermes MemoryStore 设计。

    store_type:
      'memory' — AI 对该用户的观察笔记（上限 2200 字符）
      'user'   — 用户画像（上限 1375 字符）

    每条记录是一个独立 entry，与 Hermes 的 § 分隔符条目一一对应。
    """
    __tablename__ = 'user_memories'

    id         = db.Column(db.Integer, primary_key=True)
    user_id    = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    store_type = db.Column(db.String(16), nullable=False)   # 'memory' | 'user'
    content    = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=beijing_time)
    updated_at = db.Column(db.DateTime, default=beijing_time, onupdate=beijing_time)

    user = db.relationship('User', backref=db.backref('memories', lazy='dynamic'))

    __table_args__ = (
        db.Index('ix_user_memory_lookup', 'user_id', 'store_type'),
    )


class Assistant(db.Model):
    """自定义助手表。

    每个助手有独立的 system_prompt 和技能范围（enabled_skill_ids）。
    system_prompt=None 时退回全局默认 prompt。
    enabled_skill_ids=None 时使用全量技能；传空列表 [] 则禁用所有工具。
    """
    __tablename__ = 'assistants'

    id                = db.Column(db.Integer, primary_key=True)
    user_id           = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)   # NULL = 系统预置
    name              = db.Column(db.String(64), nullable=False)
    avatar            = db.Column(db.String(255), default='')
    description       = db.Column(db.Text, default='')
    system_prompt     = db.Column(db.Text, nullable=True)          # None = 使用全局默认 prompt
    enabled_skill_ids = db.Column(db.JSON, nullable=True)          # None = 全量技能；[] = 禁用工具
    model_provider    = db.Column(db.String(32), nullable=True)    # None = 使用全局配置
    is_default        = db.Column(db.Boolean, default=False)       # 用户的默认助手
    is_system         = db.Column(db.Boolean, default=False)       # 系统预置，不可删除
    created_at        = db.Column(db.DateTime, default=beijing_time)
    updated_at        = db.Column(db.DateTime, default=beijing_time, onupdate=beijing_time)

    user         = db.relationship('User', backref=db.backref('assistants', lazy='dynamic'))
    conversations = db.relationship('Conversation', backref='assistant', lazy='dynamic')


# ─────────────────────────────────────────────────────────────────────────────
# 阶段十一：财务模块
# ─────────────────────────────────────────────────────────────────────────────

class FinanceAccount(db.Model):
    """账户表（现金/支付宝/微信/银行卡/投资）"""
    __tablename__ = 'finance_accounts'

    id         = db.Column(db.Integer, primary_key=True)
    user_id    = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    name       = db.Column(db.String(64), nullable=False)
    type       = db.Column(db.String(16), default='cash')   # cash/alipay/wechat/bank/investment
    balance    = db.Column(db.Float, default=0.0)
    color      = db.Column(db.String(32), default='#4A90D9')
    is_default = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=beijing_time)
    updated_at = db.Column(db.DateTime, default=beijing_time, onupdate=beijing_time)

    user    = db.relationship('User', backref=db.backref('finance_accounts', lazy='dynamic'))
    records = db.relationship('FinanceRecord', backref='account', lazy='dynamic')


class FinanceRecord(db.Model):
    """财务流水表（正数=收入，负数=支出）"""
    __tablename__ = 'finance_records'

    # 收支大类常量
    INCOME_CATEGORIES  = {'salary', 'freelance', 'investment_income', 'other_income'}
    EXPENSE_CATEGORIES = {
        'food', 'grocery', 'rent', 'utilities',           # 生活必需
        'transport', 'taxi', 'fuel',                       # 交通
        'shopping', 'clothing', 'electronics', 'daily',   # 购物
        'entertainment', 'travel', 'game',                 # 娱乐
        'medical', 'fitness',                              # 医疗健康
        'education', 'books', 'course',                    # 学习
        'social', 'gift',                                  # 社交
        'other_expense',                                   # 其他
    }

    id               = db.Column(db.Integer, primary_key=True)
    user_id          = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    account_id       = db.Column(db.Integer, db.ForeignKey('finance_accounts.id'), nullable=True)
    title            = db.Column(db.String(255), nullable=False)
    amount           = db.Column(db.Float, nullable=False)   # 正=收入，负=支出
    category         = db.Column(db.String(32), nullable=False, default='other_expense')
    sub_category     = db.Column(db.String(32))
    transaction_date = db.Column(db.Date, nullable=False)
    note             = db.Column(db.Text)
    is_recurring     = db.Column(db.Boolean, default=False)
    recur_rule       = db.Column(db.JSON)
    receipt_image    = db.Column(db.String(255))
    created_at       = db.Column(db.DateTime, default=beijing_time)
    updated_at       = db.Column(db.DateTime, default=beijing_time, onupdate=beijing_time)

    user = db.relationship('User', backref=db.backref('finance_records', lazy='dynamic'))

    __table_args__ = (
        db.Index('ix_fr_user_date', 'user_id', 'transaction_date'),
        db.Index('ix_fr_user_cat',  'user_id', 'category'),
    )


class FinanceBudget(db.Model):
    """月度预算表（按分类设上限，超 alert_threshold 时提醒）"""
    __tablename__ = 'finance_budgets'

    id              = db.Column(db.Integer, primary_key=True)
    user_id         = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    category        = db.Column(db.String(32), nullable=False)
    monthly_limit   = db.Column(db.Float, nullable=False)
    alert_threshold = db.Column(db.Float, default=0.8)
    is_enabled      = db.Column(db.Boolean, default=True)

    user = db.relationship('User', backref=db.backref('finance_budgets', lazy='dynamic'))

    __table_args__ = (
        db.UniqueConstraint('user_id', 'category', name='uq_budget_user_category'),
    )


class FinanceGoal(db.Model):
    """财务目标表（如存首付、应急基金）"""
    __tablename__ = 'finance_goals'

    id             = db.Column(db.Integer, primary_key=True)
    user_id        = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    title          = db.Column(db.String(255), nullable=False)
    target_amount  = db.Column(db.Float, nullable=False)
    current_amount = db.Column(db.Float, default=0.0)
    deadline       = db.Column(db.Date)
    status         = db.Column(db.String(16), default='active')  # active/achieved/abandoned
    created_at     = db.Column(db.DateTime, default=beijing_time)
    updated_at     = db.Column(db.DateTime, default=beijing_time, onupdate=beijing_time)

    user = db.relationship('User', backref=db.backref('finance_goals', lazy='dynamic'))


class AppNotification(db.Model):
    """应用内通知模型（日程提醒/截止提醒/预算预警/系统消息）"""
    __tablename__ = 'app_notifications'

    id           = db.Column(db.Integer, primary_key=True)
    user_id      = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    type         = db.Column(db.String(32), nullable=False, default='system')
    # reminder=日程提醒 deadline=截止提醒 budget=预算预警 system=系统消息
    title        = db.Column(db.String(255), nullable=False)
    content      = db.Column(db.Text, nullable=False)
    related_id   = db.Column(db.Integer, nullable=True)   # 关联对象 ID（日程/任务 ID）
    related_type = db.Column(db.String(32), nullable=True) # schedule / task / budget
    is_read      = db.Column(db.Boolean, default=False)
    created_at   = db.Column(db.DateTime, default=beijing_time)

    user = db.relationship('User', backref=db.backref('app_notifications', lazy='dynamic'))

    __table_args__ = (
        db.Index('ix_notif_user_read', 'user_id', 'is_read'),
    )


class MessageReaction(db.Model):
    """消息表情反应（一条消息可被多种 emoji 反应，同用户同 emoji 唯一）"""
    __tablename__ = 'message_reactions'

    id         = db.Column(db.Integer, primary_key=True)
    message_id = db.Column(db.Integer, db.ForeignKey('messages.id'), nullable=False)
    user_id    = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    emoji      = db.Column(db.String(16), nullable=False)  # 如 '👍' '👎' '❤️' '😂'
    created_at = db.Column(db.DateTime, default=beijing_time)

    message = db.relationship('Message', backref=db.backref('reactions', lazy='dynamic',
                                                             cascade='all, delete-orphan'))
    user    = db.relationship('User', backref=db.backref('message_reactions', lazy='dynamic'))

    __table_args__ = (
        db.UniqueConstraint('message_id', 'user_id', 'emoji', name='uq_msg_reaction'),
        db.Index('ix_reaction_message', 'message_id'),
    )