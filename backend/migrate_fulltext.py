#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
migrate_fulltext.py — 为已有 messages 表添加 FULLTEXT 索引

适用场景：数据库已通过旧版 init_mysql.py 初始化，messages 表缺少 FULLTEXT 索引。
新建数据库直接运行 init_mysql.py 即可，无需此脚本。

用法：
    python migrate_fulltext.py
"""

import os
import sys
import re
from dotenv import load_dotenv
import pymysql
from pymysql.cursors import DictCursor

load_dotenv()


def parse_db_uri(uri):
    pattern = r'^mysql\+pymysql://(.*?):(.*?)@(.*?):(\d+)/(.*?)$'
    m = re.match(pattern, uri)
    if not m:
        print(f"[错误] DATABASE_URI 格式不正确: {uri}")
        return None
    user, password, host, port, dbname = m.groups()
    return {'user': user, 'password': password, 'host': host, 'port': int(port), 'db': dbname}


def main():
    uri = os.getenv('DATABASE_URI')
    if not uri:
        print("[错误] 未找到 DATABASE_URI 环境变量")
        sys.exit(1)

    cfg = parse_db_uri(uri)
    if not cfg:
        sys.exit(1)

    conn = pymysql.connect(
        host=cfg['host'], port=cfg['port'],
        user=cfg['user'], password=cfg['password'],
        db=cfg['db'], charset='utf8mb4', cursorclass=DictCursor
    )

    try:
        with conn.cursor() as cur:
            # 检查索引是否已存在
            cur.execute("""
                SELECT INDEX_NAME
                FROM information_schema.STATISTICS
                WHERE TABLE_SCHEMA = %s
                  AND TABLE_NAME = 'messages'
                  AND INDEX_NAME = 'ft_messages_content'
            """, (cfg['db'],))
            row = cur.fetchone()

            if row:
                print("[信息] FULLTEXT 索引 ft_messages_content 已存在，无需操作。")
            else:
                print("[操作] 正在添加 FULLTEXT 索引（大表可能需要数秒）...")
                cur.execute("ALTER TABLE `messages` ADD FULLTEXT INDEX `ft_messages_content` (`content`)")
                conn.commit()
                print("[成功] FULLTEXT 索引添加完成。")

    finally:
        conn.close()


if __name__ == '__main__':
    main()
