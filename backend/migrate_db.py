"""对比 SQLAlchemy 模型定义和实际 SQLite 数据库，补齐所有缺失的列。"""
import sqlite3
from app import create_app
from app.extensions import db

# 导入所有模型，确保 metadata 里注册完整
from app.models import User, UserInfo, TokenBlocklist, WeeklyTask, WeeklySchedule, WeeklyNotification, Message, Conversation, Task, Schedule, PushConfig, Skill, Workflow, WorkflowStep
from app.models.user_info import Assistant, FinanceAccount, FinanceRecord, FinanceBudget, FinanceGoal
from app.models.fact import Fact, Entity, FactEntity

app = create_app()
with app.app_context():
    conn = sqlite3.connect('instance/wenxin.db')
    cursor = conn.cursor()

    added = []
    skipped = []

    for table_name, table in db.metadata.tables.items():
        # 读数据库里实际有的列
        cursor.execute(f'PRAGMA table_info("{table_name}")')
        rows = cursor.fetchall()
        if not rows:
            # 表不存在，跳过（create_all 已建）
            continue
        existing = {row[1] for row in rows}

        for col in table.columns:
            if col.name in existing:
                continue

            type_str = str(col.type)
            ddl = f'ALTER TABLE "{table_name}" ADD COLUMN "{col.name}" {type_str}'

            # 非空列需要默认值才能 ALTER
            if not col.nullable and col.default is None and col.server_default is None:
                ddl += ' DEFAULT \'\''

            try:
                conn.execute(ddl)
                added.append(f'{table_name}.{col.name} ({type_str})')
            except Exception as e:
                skipped.append(f'{table_name}.{col.name}: {e}')

    conn.commit()
    conn.close()

    print(f'\n=== 新增 {len(added)} 列 ===')
    for x in added:
        print(' +', x)

    if skipped:
        print(f'\n=== 跳过 {len(skipped)} ===')
        for x in skipped:
            print(' -', x)

    print('\nDone.')
