#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
migrate_fact_store.py — 为已有数据库新增事实库三张表

适用场景：数据库已通过旧版 init_mysql.py 初始化，缺少 facts / entities / fact_entities 表。
新建数据库直接运行 init_mysql.py 即可，无需此脚本。

用法：
    python migrate_fact_store.py
"""

import os, sys, re
from dotenv import load_dotenv
import pymysql
from pymysql.cursors import DictCursor

load_dotenv()


def parse_db_uri(uri):
    m = re.match(r'^mysql\+pymysql://(.*?):(.*?)@(.*?):(\d+)/(.*?)$', uri)
    if not m:
        print(f"[错误] DATABASE_URI 格式不正确"); return None
    user, password, host, port, dbname = m.groups()
    return {'user': user, 'password': password, 'host': host, 'port': int(port), 'db': dbname}


TABLES = [
    ('facts', """
        CREATE TABLE IF NOT EXISTS `facts` (
          `id` INT NOT NULL AUTO_INCREMENT,
          `user_id` INT NOT NULL,
          `content` TEXT NOT NULL,
          `category` VARCHAR(32) DEFAULT 'general',
          `tags` VARCHAR(255) DEFAULT '',
          `trust_score` FLOAT DEFAULT 0.5,
          `retrieval_count` INT DEFAULT 0,
          `helpful_count` INT DEFAULT 0,
          `source` VARCHAR(16) DEFAULT 'manual',
          `created_at` DATETIME DEFAULT NULL,
          `updated_at` DATETIME DEFAULT NULL,
          PRIMARY KEY (`id`),
          INDEX `ix_facts_user_trust` (`user_id` ASC, `trust_score` DESC),
          INDEX `ix_facts_user_category` (`user_id` ASC, `category` ASC),
          FULLTEXT INDEX `ft_facts_content_tags` (`content`, `tags`),
          CONSTRAINT `fk_facts_users`
            FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON DELETE CASCADE ON UPDATE CASCADE
        ) ENGINE = InnoDB COMMENT='结构化事实库，仿Hermes Holographic设计';
    """),
    ('entities', """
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
    """),
    ('fact_entities', """
        CREATE TABLE IF NOT EXISTS `fact_entities` (
          `fact_id` INT NOT NULL,
          `entity_id` INT NOT NULL,
          PRIMARY KEY (`fact_id`, `entity_id`),
          CONSTRAINT `fk_fe_facts`
            FOREIGN KEY (`fact_id`) REFERENCES `facts` (`id`) ON DELETE CASCADE ON UPDATE CASCADE,
          CONSTRAINT `fk_fe_entities`
            FOREIGN KEY (`entity_id`) REFERENCES `entities` (`id`) ON DELETE CASCADE ON UPDATE CASCADE
        ) ENGINE = InnoDB COMMENT='事实与实体的多对多关联';
    """),
]


def main():
    uri = os.getenv('DATABASE_URI')
    if not uri:
        print("[错误] 未找到 DATABASE_URI"); sys.exit(1)
    cfg = parse_db_uri(uri)
    if not cfg: sys.exit(1)

    conn = pymysql.connect(
        host=cfg['host'], port=cfg['port'],
        user=cfg['user'], password=cfg['password'],
        db=cfg['db'], charset='utf8mb4', cursorclass=DictCursor
    )
    try:
        with conn.cursor() as cur:
            cur.execute("SET FOREIGN_KEY_CHECKS = 0")
            for name, sql in TABLES:
                print(f"[操作] 创建表 {name}...")
                cur.execute(sql)
                print(f"[成功] {name} 就绪")
            cur.execute("SET FOREIGN_KEY_CHECKS = 1")
        conn.commit()
        print("\n[完成] 事实库三张表已就绪。")
    finally:
        conn.close()


if __name__ == '__main__':
    main()
