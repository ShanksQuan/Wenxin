"""
一次性迁移脚本：将 SQLite wenxin.db 从旧版（8张表）补全到当前模型定义的全量表结构。

涵盖：
  - 阶段二：users.wecom_userid / users.feishu_open_id
  - 阶段四：assistants 表，conversations.assistant_id
  - 阶段五：push_configs 表
  - 阶段三/四：skills / workflows / workflow_steps / assistants
  - 阶段五：push_configs
  - 阶段八：tasks / schedules 表
  - 阶段九：user_memories 表
  - fact store：facts / entities / fact_entities 表
  - 阶段十一：finance_records / finance_accounts / finance_budgets / finance_goals 表
"""

import sqlite3
import os
import sys

DB_PATH = os.path.join(os.path.dirname(__file__), 'instance', 'wenxin.db')


def get_existing_tables(cur):
    cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
    return {r[0] for r in cur.fetchall()}


def get_existing_columns(cur, table):
    cur.execute(f"PRAGMA table_info({table})")
    return {r[1] for r in cur.fetchall()}


def add_column_if_missing(cur, table, column, col_def):
    cols = get_existing_columns(cur, table)
    if column not in cols:
        cur.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_def}")
        print(f"  + {table}.{column}")
    else:
        print(f"  = {table}.{column} (already exists)")


def run():
    if not os.path.exists(DB_PATH):
        print(f"ERROR: DB not found at {DB_PATH}")
        sys.exit(1)

    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = OFF")
    cur = conn.cursor()

    existing = get_existing_tables(cur)
    print(f"Existing tables: {sorted(existing)}\n")

    # ─────────────────────────────────────────────
    # 1. users 表新增列（SQLite 不支持 ADD COLUMN UNIQUE，用索引实现）
    # ─────────────────────────────────────────────
    print("── users ──")
    add_column_if_missing(cur, 'users', 'wecom_userid',   'VARCHAR(64)')
    add_column_if_missing(cur, 'users', 'feishu_open_id', 'VARCHAR(64)')
    cur.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_users_wecom_userid    ON users(wecom_userid)    WHERE wecom_userid IS NOT NULL")
    cur.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_users_feishu_open_id  ON users(feishu_open_id)  WHERE feishu_open_id IS NOT NULL")

    # ─────────────────────────────────────────────
    # 2. assistants 表
    # ─────────────────────────────────────────────
    print("\n── assistants ──")
    if 'assistants' not in existing:
        cur.execute("""
            CREATE TABLE assistants (
                id                INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id           INTEGER REFERENCES users(id) ON DELETE CASCADE,
                name              VARCHAR(64) NOT NULL,
                avatar            VARCHAR(255) DEFAULT '',
                description       TEXT DEFAULT '',
                system_prompt     TEXT,
                enabled_skill_ids TEXT,
                model_provider    VARCHAR(32),
                is_default        BOOLEAN DEFAULT 0,
                is_system         BOOLEAN DEFAULT 0,
                created_at        DATETIME,
                updated_at        DATETIME
            )
        """)
        print("  + assistants (created)")
    else:
        print("  = assistants (already exists)")

    # ─────────────────────────────────────────────
    # 3. conversations 新增 assistant_id
    # ─────────────────────────────────────────────
    print("\n── conversations ──")
    add_column_if_missing(cur, 'conversations', 'assistant_id', 'INTEGER REFERENCES assistants(id)')

    # ─────────────────────────────────────────────
    # 4. push_configs 表
    # ─────────────────────────────────────────────
    print("\n── push_configs ──")
    if 'push_configs' not in existing:
        cur.execute("""
            CREATE TABLE push_configs (
                id                       INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id                  INTEGER NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
                channel                  VARCHAR(32) DEFAULT 'wecom',
                channel_user_id          VARCHAR(64),
                reminder_advance_minutes INTEGER DEFAULT 30,
                is_enabled               BOOLEAN DEFAULT 1
            )
        """)
        print("  + push_configs (created)")
    else:
        print("  = push_configs (already exists)")

    # ─────────────────────────────────────────────
    # 5. skills / workflows / workflow_steps
    # ─────────────────────────────────────────────
    print("\n── skills ──")
    if 'skills' not in existing:
        cur.execute("""
            CREATE TABLE skills (
                id                INTEGER PRIMARY KEY AUTOINCREMENT,
                name              VARCHAR(64) NOT NULL UNIQUE,
                display_name      VARCHAR(64) NOT NULL,
                description       TEXT NOT NULL,
                parameters_schema TEXT,
                executor_type     VARCHAR(16) NOT NULL,
                executor_ref      VARCHAR(255),
                is_enabled        BOOLEAN DEFAULT 1,
                is_system         BOOLEAN DEFAULT 0,
                category          VARCHAR(32) DEFAULT 'productivity',
                created_at        DATETIME
            )
        """)
        print("  + skills (created)")
    else:
        print("  = skills (already exists)")

    print("\n── workflows ──")
    if 'workflows' not in existing:
        cur.execute("""
            CREATE TABLE workflows (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                skill_id    INTEGER NOT NULL REFERENCES skills(id) ON DELETE CASCADE,
                name        VARCHAR(64) NOT NULL,
                description TEXT,
                created_at  DATETIME
            )
        """)
        print("  + workflows (created)")
    else:
        print("  = workflows (already exists)")

    print("\n── workflow_steps ──")
    if 'workflow_steps' not in existing:
        cur.execute("""
            CREATE TABLE workflow_steps (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                workflow_id INTEGER NOT NULL REFERENCES workflows(id) ON DELETE CASCADE,
                step_order  INTEGER NOT NULL,
                step_type   VARCHAR(16) NOT NULL,
                config      TEXT NOT NULL
            )
        """)
        print("  + workflow_steps (created)")
    else:
        print("  = workflow_steps (already exists)")

    # ─────────────────────────────────────────────
    # 6. tasks / schedules（阶段八）
    # ─────────────────────────────────────────────
    print("\n── tasks ──")
    if 'tasks' not in existing:
        cur.execute("""
            CREATE TABLE tasks (
                id                INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id           INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                title             VARCHAR(255) NOT NULL,
                description       TEXT,
                category          VARCHAR(32) DEFAULT 'work',
                priority          SMALLINT DEFAULT 2,
                status            VARCHAR(16) DEFAULT 'todo',
                deadline          DATETIME,
                estimated_minutes INTEGER,
                is_recurring      BOOLEAN DEFAULT 0,
                recur_rule        TEXT,
                recur_end_date    DATE,
                created_at        DATETIME,
                updated_at        DATETIME
            )
        """)
        print("  + tasks (created)")
    else:
        print("  = tasks (already exists)")

    print("\n── schedules ──")
    if 'schedules' not in existing:
        cur.execute("""
            CREATE TABLE schedules (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                task_id     INTEGER REFERENCES tasks(id) ON DELETE SET NULL,
                title       VARCHAR(255),
                actual_date DATE NOT NULL,
                slot_index  INTEGER,
                start_time  TIME,
                end_time    TIME,
                completed   BOOLEAN DEFAULT 0,
                color       VARCHAR(32) DEFAULT '#EAD7FF',
                reminded    BOOLEAN DEFAULT 0,
                created_at  DATETIME
            )
        """)
        print("  + schedules (created)")
    else:
        print("  = schedules (already exists)")

    # ─────────────────────────────────────────────
    # 7. user_memories（阶段九 / Hermes）
    # ─────────────────────────────────────────────
    print("\n── user_memories ──")
    if 'user_memories' not in existing:
        cur.execute("""
            CREATE TABLE user_memories (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                store_type VARCHAR(16) NOT NULL,
                content    TEXT NOT NULL,
                created_at DATETIME,
                updated_at DATETIME
            )
        """)
        cur.execute("CREATE INDEX IF NOT EXISTS ix_user_memory_lookup ON user_memories(user_id, store_type)")
        print("  + user_memories (created)")
    else:
        print("  = user_memories (already exists)")

    # ─────────────────────────────────────────────
    # 8. facts / entities / fact_entities（FactStore）
    # ─────────────────────────────────────────────
    print("\n── facts ──")
    if 'facts' not in existing:
        cur.execute("""
            CREATE TABLE facts (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                content         TEXT NOT NULL,
                category        VARCHAR(32) DEFAULT 'general',
                tags            VARCHAR(255) DEFAULT '',
                trust_score     REAL DEFAULT 0.5,
                retrieval_count INTEGER DEFAULT 0,
                helpful_count   INTEGER DEFAULT 0,
                source          VARCHAR(16) DEFAULT 'manual',
                created_at      DATETIME,
                updated_at      DATETIME
            )
        """)
        cur.execute("CREATE INDEX IF NOT EXISTS ix_facts_user_trust ON facts(user_id, trust_score)")
        cur.execute("CREATE INDEX IF NOT EXISTS ix_facts_user_category ON facts(user_id, category)")
        print("  + facts (created)")
    else:
        print("  = facts (already exists)")

    print("\n── entities ──")
    if 'entities' not in existing:
        cur.execute("""
            CREATE TABLE entities (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                name        VARCHAR(255) NOT NULL,
                entity_type VARCHAR(32) DEFAULT 'unknown',
                aliases     TEXT DEFAULT '',
                created_at  DATETIME,
                UNIQUE(user_id, name)
            )
        """)
        print("  + entities (created)")
    else:
        print("  = entities (already exists)")

    print("\n── fact_entities ──")
    if 'fact_entities' not in existing:
        cur.execute("""
            CREATE TABLE fact_entities (
                fact_id   INTEGER NOT NULL REFERENCES facts(id) ON DELETE CASCADE,
                entity_id INTEGER NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
                PRIMARY KEY (fact_id, entity_id)
            )
        """)
        print("  + fact_entities (created)")
    else:
        print("  = fact_entities (already exists)")

    # ─────────────────────────────────────────────
    # 9. 财务四表（阶段十一）
    # ─────────────────────────────────────────────
    print("\n── finance_accounts ──")
    if 'finance_accounts' not in existing:
        cur.execute("""
            CREATE TABLE finance_accounts (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                name       VARCHAR(64) NOT NULL,
                type       VARCHAR(16) DEFAULT 'cash',
                balance    REAL DEFAULT 0.0,
                color      VARCHAR(32) DEFAULT '#4A90D9',
                is_default BOOLEAN DEFAULT 0,
                created_at DATETIME,
                updated_at DATETIME
            )
        """)
        print("  + finance_accounts (created)")
    else:
        print("  = finance_accounts (already exists)")

    print("\n── finance_records ──")
    if 'finance_records' not in existing:
        cur.execute("""
            CREATE TABLE finance_records (
                id               INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id          INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                account_id       INTEGER REFERENCES finance_accounts(id) ON DELETE SET NULL,
                title            VARCHAR(255) NOT NULL,
                amount           REAL NOT NULL,
                category         VARCHAR(32) NOT NULL DEFAULT 'other_expense',
                sub_category     VARCHAR(32),
                transaction_date DATE NOT NULL,
                note             TEXT,
                is_recurring     BOOLEAN DEFAULT 0,
                recur_rule       TEXT,
                receipt_image    VARCHAR(255),
                created_at       DATETIME,
                updated_at       DATETIME
            )
        """)
        cur.execute("CREATE INDEX IF NOT EXISTS ix_fr_user_date ON finance_records(user_id, transaction_date)")
        cur.execute("CREATE INDEX IF NOT EXISTS ix_fr_user_cat  ON finance_records(user_id, category)")
        print("  + finance_records (created)")
    else:
        print("  = finance_records (already exists)")

    print("\n── finance_budgets ──")
    if 'finance_budgets' not in existing:
        cur.execute("""
            CREATE TABLE finance_budgets (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                category        VARCHAR(32) NOT NULL,
                monthly_limit   REAL NOT NULL,
                alert_threshold REAL DEFAULT 0.8,
                is_enabled      BOOLEAN DEFAULT 1,
                UNIQUE(user_id, category)
            )
        """)
        print("  + finance_budgets (created)")
    else:
        print("  = finance_budgets (already exists)")

    print("\n── finance_goals ──")
    if 'finance_goals' not in existing:
        cur.execute("""
            CREATE TABLE finance_goals (
                id             INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id        INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                title          VARCHAR(255) NOT NULL,
                target_amount  REAL NOT NULL,
                current_amount REAL DEFAULT 0.0,
                deadline       DATE,
                status         VARCHAR(16) DEFAULT 'active',
                created_at     DATETIME,
                updated_at     DATETIME
            )
        """)
        print("  + finance_goals (created)")
    else:
        print("  = finance_goals (already exists)")

    conn.commit()
    conn.close()

    # 验证结果
    conn2 = sqlite3.connect(DB_PATH)
    cur2 = conn2.cursor()
    cur2.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
    final_tables = [r[0] for r in cur2.fetchall()]
    conn2.close()

    print(f"\n=== 迁移完成，共 {len(final_tables)} 张表 ===")
    for t in final_tables:
        print(f"  {t}")


if __name__ == '__main__':
    run()
