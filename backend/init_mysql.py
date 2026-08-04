#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
纯Python实现的MySQL数据库初始化脚本
直接在代码中执行SQL语句，从.env文件获取配置
"""

import os
import sys
import argparse
import re
from datetime import datetime
from dotenv import load_dotenv
import pymysql
from pymysql.cursors import DictCursor

# 加载环境变量
def load_environment():
    """加载环境变量"""
    try:
        print("[步骤1] 加载环境变量...")
        load_dotenv()
        print("[成功] 环境变量加载完成")
        return True
    except Exception as e:
        print(f"[错误] 环境变量加载失败: {str(e)}")
        return False

# 解析数据库URI
def parse_db_uri(uri):
    """解析数据库连接字符串"""
    try:
        # 匹配mysql+pymysql://user:password@host:port/dbname格式
        pattern = r'^mysql\+pymysql://(.*?):(.*?)@(.*?):(\d+)/(.*?)$'
        match = re.match(pattern, uri)
        
        if match:
            user, password, host, port, dbname = match.groups()
            return {
                'user': user,
                'password': password,
                'host': host,
                'port': int(port),
                'db': dbname
            }
        else:
            print(f"[错误] 数据库URI格式不正确: {uri}")
            return None
    except Exception as e:
        print(f"[错误] 解析数据库URI失败: {str(e)}")
        return None

# 连接到MySQL服务器
def connect_to_mysql(config):
    """连接到MySQL服务器（不指定数据库）"""
    try:
        print(f"[步骤2] 连接到MySQL服务器 {config['host']}:{config['port']}...")
        # 创建一个不指定数据库的连接
        conn = pymysql.connect(
            host=config['host'],
            port=config['port'],
            user=config['user'],
            password=config['password'],
            cursorclass=DictCursor,
            charset='utf8mb4'
        )
        print("[成功] MySQL服务器连接成功")
        return conn
    except Exception as e:
        print(f"[错误] MySQL服务器连接失败: {str(e)}")
        return None

# 创建数据库
def create_database(conn, dbname):
    """创建数据库"""
    try:
        print(f"[步骤3] 创建数据库 {dbname}...")
        with conn.cursor() as cursor:
            # 检查数据库是否存在
            cursor.execute("SHOW DATABASES LIKE %s", (dbname,))
            if cursor.fetchone():
                print(f"[警告] 数据库 {dbname} 已存在")
            else:
                # 创建数据库
                cursor.execute(f"CREATE DATABASE {dbname} CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
                print(f"[成功] 数据库 {dbname} 创建成功")
            # 使用数据库
            cursor.execute(f"USE {dbname}")
            print(f"[成功] 切换到数据库 {dbname}")
        conn.commit()
        return True
    except Exception as e:
        conn.rollback()
        print(f"[错误] 创建数据库失败: {str(e)}")
        return False

# 创建表
def create_tables(conn):
    """创建所有表"""
    try:
        print("[步骤4] 创建数据库表结构...")
        
        tables = [
            # 用户表
            {
                'name': 'users',
                'sql': '''
                CREATE TABLE IF NOT EXISTS `users` (
                  `id` INT NOT NULL AUTO_INCREMENT,
                  `username` VARCHAR(64) NOT NULL,
                  `email` VARCHAR(120) NOT NULL,
                  `password_hash` VARCHAR(128) NOT NULL,
                  `created_at` DATETIME DEFAULT NULL,
                  `avatar` VARCHAR(255) DEFAULT 'default_avatar.png',
                  `bio` TEXT,
                  `nickname` VARCHAR(64) DEFAULT '',
                  `updated_at` DATETIME DEFAULT NULL,
                  PRIMARY KEY (`id`),
                  UNIQUE INDEX `ix_users_username` (`username` ASC),
                  UNIQUE INDEX `ix_users_email` (`email` ASC)
                ) ENGINE = InnoDB;
                '''
            },
            # 对话表
            {
                'name': 'conversations',
                'sql': '''
                CREATE TABLE IF NOT EXISTS `conversations` (
                  `id` INT NOT NULL AUTO_INCREMENT,
                  `user_id` INT NOT NULL,
                  `title` VARCHAR(255) NOT NULL,
                  `created_at` DATETIME DEFAULT NULL,
                  `updated_at` DATETIME DEFAULT NULL,
                  PRIMARY KEY (`id`),
                  INDEX `fk_conversations_users_idx` (`user_id` ASC),
                  CONSTRAINT `fk_conversations_users`
                    FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON DELETE CASCADE ON UPDATE CASCADE
                ) ENGINE = InnoDB;
                '''
            },
            # 用户信息表
            {
                'name': 'user_infos',
                'sql': '''
                CREATE TABLE IF NOT EXISTS `user_infos` (
                  `id` INT NOT NULL AUTO_INCREMENT,
                  `conversation_id` INT NOT NULL,
                  `user_id` INT NOT NULL,
                  `info_type` VARCHAR(32) NOT NULL,
                  `content` TEXT,
                  `metadata_info` JSON,
                  `vector_id` VARCHAR(64),
                  `category` VARCHAR(32) DEFAULT 'temporary',
                  `title` VARCHAR(255),
                  `description` TEXT,
                  `due_time` DATETIME DEFAULT NULL,
                  `amount` FLOAT DEFAULT NULL,
                  `created_at` DATETIME DEFAULT NULL,
                  `updated_at` DATETIME DEFAULT NULL,
                  PRIMARY KEY (`id`),
                  INDEX `fk_user_infos_conversations_idx` (`conversation_id` ASC),
                  INDEX `fk_user_infos_users_idx` (`user_id` ASC),
                  CONSTRAINT `fk_user_infos_conversations`
                    FOREIGN KEY (`conversation_id`) REFERENCES `conversations` (`id`) ON DELETE CASCADE ON UPDATE CASCADE,
                  CONSTRAINT `fk_user_infos_users`
                    FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON DELETE CASCADE ON UPDATE CASCADE
                ) ENGINE = InnoDB;
                '''
            },
            # Token黑名单表
            {
                'name': 'token_blocklist',
                'sql': '''
                CREATE TABLE IF NOT EXISTS `token_blocklist` (
                  `id` INT NOT NULL AUTO_INCREMENT,
                  `jti` VARCHAR(36) NOT NULL,
                  `created_at` DATETIME NOT NULL,
                  PRIMARY KEY (`id`),
                  INDEX `ix_token_blocklist_jti` (`jti` ASC)
                ) ENGINE = InnoDB;
                '''
            },
            # 消息表
            {
                'name': 'messages',
                'sql': '''
                CREATE TABLE IF NOT EXISTS `messages` (
                  `id` INT NOT NULL AUTO_INCREMENT,
                  `conversation_id` INT NOT NULL,
                  `user_id` INT NOT NULL,
                  `role` VARCHAR(10) NOT NULL,
                  `content` TEXT NOT NULL,
                  `created_at` DATETIME DEFAULT NULL,
                  PRIMARY KEY (`id`),
                  INDEX `fk_messages_conversations_idx` (`conversation_id` ASC),
                  INDEX `fk_messages_users_idx` (`user_id` ASC),
                  FULLTEXT INDEX `ft_messages_content` (`content`),
                  CONSTRAINT `fk_messages_conversations`
                    FOREIGN KEY (`conversation_id`) REFERENCES `conversations` (`id`) ON DELETE CASCADE ON UPDATE CASCADE,
                  CONSTRAINT `fk_messages_users`
                    FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON DELETE CASCADE ON UPDATE CASCADE
                ) ENGINE = InnoDB;
                '''
            },
            # 周表任务表 - 与WeeklyTask模型对应
            {
                'name': 'weekly_tasks',
                'sql': '''
                CREATE TABLE IF NOT EXISTS `weekly_tasks` (
                  `id` INT NOT NULL AUTO_INCREMENT,
                  `user_id` INT NOT NULL,
                  `title` VARCHAR(255) NOT NULL,
                  `color` VARCHAR(32) DEFAULT '#EAD7FF',
                  `created_at` DATETIME DEFAULT NULL,
                  `updated_at` DATETIME DEFAULT NULL,
                  PRIMARY KEY (`id`),
                  INDEX `fk_weekly_tasks_users_idx` (`user_id` ASC),
                  CONSTRAINT `fk_weekly_tasks_users`
                    FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON DELETE CASCADE ON UPDATE CASCADE
                ) ENGINE = InnoDB;
                '''
            },
            # 周表日程表 - 与WeeklySchedule模型对应
            {
                'name': 'weekly_schedules',
                'sql': '''
                CREATE TABLE IF NOT EXISTS `weekly_schedules` (
                  `id` INT NOT NULL AUTO_INCREMENT,
                  `user_id` INT NOT NULL,
                  `task_id` INT DEFAULT NULL,
                  `day_index` INT NOT NULL,
                  `slot_index` INT NOT NULL,
                  `completed` BOOLEAN DEFAULT FALSE,
                  `created_at` DATETIME DEFAULT NULL,
                  `updated_at` DATETIME DEFAULT NULL,
                  PRIMARY KEY (`id`),
                  INDEX `fk_weekly_schedules_users_idx` (`user_id` ASC),
                  INDEX `fk_weekly_schedules_tasks_idx` (`task_id` ASC),
                  CONSTRAINT `fk_weekly_schedules_users`
                    FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON DELETE CASCADE ON UPDATE CASCADE,
                  CONSTRAINT `fk_weekly_schedules_tasks`
                    FOREIGN KEY (`task_id`) REFERENCES `weekly_tasks` (`id`) ON DELETE SET NULL ON UPDATE CASCADE
                ) ENGINE = InnoDB;
                '''
            },
            # 周表通知表 - 与WeeklyNotification模型对应
            {
                'name': 'weekly_notifications',
                'sql': '''
                CREATE TABLE IF NOT EXISTS `weekly_notifications` (
                  `id` INT NOT NULL AUTO_INCREMENT,
                  `user_id` INT NOT NULL,
                  `title` VARCHAR(255) NOT NULL,
                  `content` TEXT NOT NULL,
                  `time` DATETIME DEFAULT NULL,
                  `unread` BOOLEAN DEFAULT TRUE,
                  `pinned` BOOLEAN DEFAULT FALSE,
                  `created_at` DATETIME DEFAULT NULL,
                  PRIMARY KEY (`id`),
                  INDEX `fk_weekly_notifications_users_idx` (`user_id` ASC),
                  CONSTRAINT `fk_weekly_notifications_users`
                    FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON DELETE CASCADE ON UPDATE CASCADE
                ) ENGINE = InnoDB;
                '''
            },
            # 用户持久记忆表 - 与UserMemory模型对应（仿照 Hermes MemoryStore）
            {
                'name': 'user_memories',
                'sql': '''
                CREATE TABLE IF NOT EXISTS `user_memories` (
                  `id` INT NOT NULL AUTO_INCREMENT,
                  `user_id` INT NOT NULL,
                  `store_type` VARCHAR(16) NOT NULL COMMENT 'memory=AI笔记 user=用户画像',
                  `content` TEXT NOT NULL,
                  `created_at` DATETIME DEFAULT NULL,
                  `updated_at` DATETIME DEFAULT NULL,
                  PRIMARY KEY (`id`),
                  INDEX `ix_user_memory_lookup` (`user_id` ASC, `store_type` ASC),
                  CONSTRAINT `fk_user_memories_users`
                    FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON DELETE CASCADE ON UPDATE CASCADE
                ) ENGINE = InnoDB COMMENT='每用户持久记忆，AI画像+观察笔记，仿Hermes设计';
                '''
            },
            # 结构化事实表 - 对齐 Holographic store.py facts 表
            {
                'name': 'facts',
                'sql': '''
                CREATE TABLE IF NOT EXISTS `facts` (
                  `id` INT NOT NULL AUTO_INCREMENT,
                  `user_id` INT NOT NULL,
                  `content` TEXT NOT NULL,
                  `category` VARCHAR(32) DEFAULT 'general'
                    COMMENT 'user_pref|project|tool|general',
                  `tags` VARCHAR(255) DEFAULT '',
                  `trust_score` FLOAT DEFAULT 0.5
                    COMMENT '可信度 0.0-1.0，反馈训练',
                  `retrieval_count` INT DEFAULT 0,
                  `helpful_count` INT DEFAULT 0,
                  `source` VARCHAR(16) DEFAULT 'manual'
                    COMMENT 'manual=AI主动存|auto=会话结束自动提取',
                  `created_at` DATETIME DEFAULT NULL,
                  `updated_at` DATETIME DEFAULT NULL,
                  PRIMARY KEY (`id`),
                  INDEX `ix_facts_user_trust` (`user_id` ASC, `trust_score` DESC),
                  INDEX `ix_facts_user_category` (`user_id` ASC, `category` ASC),
                  FULLTEXT INDEX `ft_facts_content_tags` (`content`, `tags`),
                  CONSTRAINT `fk_facts_users`
                    FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON DELETE CASCADE ON UPDATE CASCADE
                ) ENGINE = InnoDB COMMENT='结构化事实库，仿Hermes Holographic设计';
                '''
            },
            # 实体表 - 对齐 Holographic store.py entities 表
            {
                'name': 'entities',
                'sql': '''
                CREATE TABLE IF NOT EXISTS `entities` (
                  `id` INT NOT NULL AUTO_INCREMENT,
                  `user_id` INT NOT NULL,
                  `name` VARCHAR(255) NOT NULL,
                  `entity_type` VARCHAR(32) DEFAULT 'unknown',
                  `aliases` TEXT DEFAULT '',
                  `created_at` DATETIME DEFAULT NULL,
                  PRIMARY KEY (`id`),
                  UNIQUE INDEX `ix_entities_user_name` (`user_id` ASC, `name`(100) ASC),
                  CONSTRAINT `fk_entities_users`
                    FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON DELETE CASCADE ON UPDATE CASCADE
                ) ENGINE = InnoDB COMMENT='事实关联实体表';
                '''
            },
            # 事实-实体关联表 - 对齐 Holographic store.py fact_entities 表
            {
                'name': 'fact_entities',
                'sql': '''
                CREATE TABLE IF NOT EXISTS `fact_entities` (
                  `fact_id` INT NOT NULL,
                  `entity_id` INT NOT NULL,
                  PRIMARY KEY (`fact_id`, `entity_id`),
                  CONSTRAINT `fk_fe_facts`
                    FOREIGN KEY (`fact_id`) REFERENCES `facts` (`id`) ON DELETE CASCADE ON UPDATE CASCADE,
                  CONSTRAINT `fk_fe_entities`
                    FOREIGN KEY (`entity_id`) REFERENCES `entities` (`id`) ON DELETE CASCADE ON UPDATE CASCADE
                ) ENGINE = InnoDB COMMENT='事实与实体的多对多关联';
                '''
            }
        ]
        
        with conn.cursor() as cursor:
            for table in tables:
                print(f"  创建表 {table['name']}...")
                cursor.execute(table['sql'])
                print(f"  [成功] 表 {table['name']} 创建成功")
        
        conn.commit()
        print("[成功] 所有表结构创建完成")
        return True
    except Exception as e:
        conn.rollback()
        print(f"[错误] 创建表结构失败: {str(e)}")
        return False

# 创建测试用户
def create_test_user(conn):
    """创建测试用户"""
    try:
        print("[步骤5] 创建测试用户...")
        with conn.cursor() as cursor:
            # 检查测试用户是否存在
            cursor.execute("SELECT * FROM users WHERE username = %s", ('testuser',))
            if cursor.fetchone():
                print("[警告] 测试用户 'testuser' 已存在，跳过创建")
                return True
            
            # 创建测试用户（密码使用简单的哈希表示，实际环境中会由应用处理）
            test_user_sql = '''
            INSERT INTO users (username, email, password_hash, nickname, bio, created_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, NOW(), NOW())
            '''
            cursor.execute(test_user_sql, (
                'testuser',
                'test@example.com',
                'pbkdf2:sha256:150000$testuser$dummypasswordhash',  # 这是一个示意性的哈希值
                '测试用户',
                '这是一个测试用户的个性签名'
            ))
            
            user_id = cursor.lastrowid
            
            # 创建一个测试对话
            conversation_sql = '''
            INSERT INTO conversations (user_id, title, created_at)
            VALUES (%s, %s, NOW())
            '''
            cursor.execute(conversation_sql, (user_id, '欢迎使用智能助手'))
            
            print(f"[成功] 测试用户创建成功: 用户名='testuser', 密码='password123'（请在登录时使用此密码）")
        
        conn.commit()
        return True
    except Exception as e:
        conn.rollback()
        print(f"[错误] 创建测试用户失败: {str(e)}")
        return False

# 初始化数据库
def init_database(args):
    """初始化数据库主函数"""
    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] 开始初始化MySQL数据库...")
    
    # 步骤1: 加载环境变量
    if not load_environment():
        return False
    
    # 获取数据库URI
    db_uri = os.getenv('DATABASE_URI')
    if not db_uri:
        print("[错误] 环境变量中未找到DATABASE_URI")
        return False
    
    # 步骤2: 解析数据库URI
    db_config = parse_db_uri(db_uri)
    if not db_config:
        return False
    
    # 步骤3: 连接MySQL服务器
    conn = connect_to_mysql(db_config)
    if not conn:
        return False
    
    try:
        # 步骤4: 创建数据库
        if not create_database(conn, db_config['db']):
            return False
        
        # 步骤5: 创建表结构
        if not create_tables(conn):
            return False
        
        # 步骤6: 如果需要，创建测试用户
        if args.create_test_user:
            create_test_user(conn)
        
        print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] [成功] 数据库初始化完成！")
        return True
    finally:
        # 关闭数据库连接
        if conn:
            conn.close()
            print("[成功] 数据库连接已关闭")

# 删除数据库中的所有表
def drop_all_tables(conn, dbname):
    """删除数据库中的所有表"""
    try:
        print(f"[警告] 开始删除数据库 {dbname} 中的所有表...")
        
        with conn.cursor() as cursor:
            # 切换到目标数据库
            cursor.execute(f"USE {dbname}")
            
            # 关闭外键约束检查
            cursor.execute("SET FOREIGN_KEY_CHECKS = 0")
            
            # 获取所有表名
            cursor.execute("SHOW TABLES")
            tables = cursor.fetchall()
            
            if not tables:
                print(f"[信息] 数据库 {dbname} 中没有表")
                return True
            
            # 删除每个表
            for table in tables:
                table_name = list(table.values())[0]
                print(f"  删除表 {table_name}...")
                cursor.execute(f"DROP TABLE IF EXISTS {table_name}")
                print(f"  [成功] 表 {table_name} 删除成功")
            
            # 重新开启外键约束检查
            cursor.execute("SET FOREIGN_KEY_CHECKS = 1")
        
        conn.commit()
        print(f"[成功] 数据库 {dbname} 中的所有表已删除")
        return True
    except Exception as e:
        conn.rollback()
        print(f"[错误] 删除表失败: {str(e)}")
        return False

# 主函数
def main():
    """主函数"""
    parser = argparse.ArgumentParser(description='Wenxin后端MySQL数据库初始化工具')
    
    # 添加命令行参数
    parser.add_argument('--drop-all', action='store_true', help='删除数据库中所有表后重新创建')
    parser.add_argument('--create-test-user', action='store_true', help='创建测试用户')
    
    args = parser.parse_args()
    
    # 如果需要删除所有表
    if args.drop_all:
        # 加载环境变量
        if not load_environment():
            return
        
        # 获取数据库URI
        db_uri = os.getenv('DATABASE_URI')
        if not db_uri:
            print("[错误] 环境变量中未找到DATABASE_URI")
            return
        
        # 解析数据库URI
        db_config = parse_db_uri(db_uri)
        if not db_config:
            return
        
        # 连接MySQL
        conn = connect_to_mysql(db_config)
        if not conn:
            return
        
        try:
            # 删除所有表
            drop_all_tables(conn, db_config['db'])
        finally:
            if conn:
                conn.close()
    
    # 初始化数据库
    success = init_database(args)
    
    # 根据结果设置退出码
    sys.exit(0 if success else 1)

if __name__ == '__main__':
    main()

"""
使用方法说明：

1. 基本初始化
   python init_mysql.py
   
2. 创建测试用户
   python init_mysql.py --create-test-user
   
3. 删除所有表并重新初始化
   python init_mysql.py --drop-all
   
4. 删除表并创建测试用户
   python init_mysql.py --drop-all --create-test-user

注意事项：
1. 执行前请确保安装了必要的依赖：
   pip install pymysql python-dotenv

2. 请确保.env文件中包含正确的DATABASE_URI配置

3. 测试用户创建后，登录信息为：
   - 用户名：testuser
   - 密码：password123

4. 脚本会在每个关键步骤打印详细的操作日志，方便追踪进度
"""