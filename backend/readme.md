# Wenxin Backend

## 项目概述

Wenxin Backend 是一个基于 Flask 的智能个人助手后端服务，通过企业微信 Webhook 接收消息，驱动 AI 完成任务管理、日程安排、财务记录、知识库同步等功能。

AI 核心采用 **ReAct Agent 架构**（Reasoning + Acting 闭环），大模型通过 Function Calling 声明意图，后端执行层负责实际操作。内置**双模型路由**：纯对话走快速模型秒级响应，涉及工具调用才切换到推理模型，兼顾速度与准确性。

---

## 目录

- [技术栈](#技术栈)
- [环境配置与启动流程](#环境配置与启动流程)
- [项目结构](#项目结构)
- [核心架构详解](#核心架构详解)
- [核心模块说明](#核心模块说明)
- [定时任务](#定时任务)
- [API 路由总览](#api-路由总览)
- [数据库结构](#数据库结构)
- [敏感文件说明](#敏感文件说明)

---

## 技术栈

| 分类 | 技术 |
|------|------|
| Web 框架 | Flask 3.x |
| ORM | SQLAlchemy |
| 数据库 | SQLite（开发）/ MySQL（生产） + MongoDB（知识库） |
| 认证 | JWT（Flask-JWT-Extended） |
| AI 服务 | MiniMax（主力 LLM，Function Calling） + DashScope（图片 OCR） |
| AI 架构 | ReAct Agent + 双模型路由 |
| 消息通道 | 企业微信 Webhook |
| 定时任务 | APScheduler |
| 包管理 | uv |

---

## 环境配置与启动流程

### 前置要求

- Python 3.10 或以上
- [uv](https://docs.astral.sh/uv/)（Python 包管理工具）

### 安装 uv

```bash
# macOS / Linux
curl -LsSf https://astral.sh/uv/install.sh | sh

# Windows（PowerShell）
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

### 启动步骤

```bash
# 1. 安装依赖
uv sync

# 2. 配置环境变量（参考 .env.example）
cp .env.example .env
# 编辑 .env，填写实际配置

# 3. 启动服务（开发）
uv run python run.py

# 4. 启动服务（生产，gunicorn）
uv run gunicorn -w 2 -b 0.0.0.0:5000 run:app
```

### 数据库迁移

首次启动时 Flask 自动创建所有表。如果后续模型新增了字段，运行迁移脚本补齐：

```bash
uv run python migrate_db.py
```

### 环境变量说明

参考 `.env.example`，主要配置项：

```env
# 应用
SECRET_KEY=
DATABASE_URI=sqlite:///wenxin.db
MONGODB_URI=mongodb://...

# MiniMax（主力 AI）
MINIMAX_API_KEY=
MINIMAX_GROUP_ID=
MINIMAX_MODEL=MiniMax-M2.7
MINIMAX_FAST_MODEL=MiniMax-M2.5-highspeed

# DashScope（图片 OCR，可选）
DASHSCOPE_API_KEY=

# 企业微信
WECOM_CORPID=
WECOM_CORPSECRET=
WECOM_AGENT_ID=
WECOM_TOKEN=
WECOM_ENCODING_AES_KEY=
```

---

## 项目结构

```
wenxin_backend/
├── app/
│   ├── __init__.py          # 应用工厂，初始化扩展、注册蓝图、启动定时器
│   ├── config.py            # 环境配置（Dev / Prod）
│   ├── extensions.py        # Flask 扩展 + APScheduler 定时任务注册
│   ├── channels/
│   │   ├── wecom.py         # 企业微信：获取 access_token、发送消息
│   │   └── wxcrypt.py       # 企业微信消息加解密（AES-256-CBC）
│   ├── models/
│   │   ├── __init__.py      # 统一导出所有模型
│   │   ├── user_info.py     # SQLAlchemy 模型（用户、对话、任务、财务等）
│   │   ├── fact.py          # 知识事实图谱模型（Fact / Entity）
│   │   └── mongodb.py       # MongoDB 知识库管理器
│   ├── providers/
│   │   ├── base.py          # ModelProvider 抽象基类
│   │   ├── minimax.py       # MiniMax 提供商（OpenAI 兼容接口，双模型）
│   │   └── dashscope.py     # DashScope 提供商（图片 OCR）
│   ├── routes/
│   │   ├── __init__.py      # 注册所有蓝图
│   │   ├── auth.py          # 认证：注册 / 登录 / 登出 / 资料
│   │   ├── conversation.py  # 对话管理，ReAct Agent 调用入口
│   │   ├── wecom.py         # 企业微信 Webhook：URL 验证 + 消息接收
│   │   ├── tasks.py         # 任务管理 REST 接口
│   │   ├── skills.py        # 技能管理 REST 接口
│   │   ├── assistants.py    # 助手配置 REST 接口
│   │   ├── weekly.py        # 周表管理（禁止修改，前端直接依赖）
│   │   ├── process.py       # 信息上传（文本 / 图片）
│   │   └── chart.py         # 图表数据
│   ├── scheduler/
│   │   └── jobs.py          # 定时任务函数（提醒扫描、逾期标记、财务报告）
│   └── utils/
│       ├── ai_process.py    # ReAct Agent 核心（双模型路由 + 工具调度）
│       ├── context_manager.py  # 对话上下文裁剪（MAX_ITERATIONS=5）
│       ├── user_memory.py   # 用户记忆持久化
│       ├── fact_store.py    # 知识事实存取
│       ├── session_search.py   # 历史消息搜索
│       ├── file_generator.py   # 文件生成（从 AI 回复提取附件）
│       ├── file_reader.py   # 文件解析
│       ├── finance_card.py  # 财务卡片格式化
│       ├── time_utils.py    # 时间解析工具
│       └── auth.py          # 认证工具函数
├── migrate_db.py            # SQLite 列补齐迁移脚本
├── run.py                   # 应用入口
├── pyproject.toml           # uv 依赖配置
├── requirements.txt         # pip 依赖（备用）
└── .env.example             # 环境变量模板
```

---

## 核心架构详解

### 消息处理流程（企业微信 Webhook）

```
企业微信用户发消息
        │
        ▼
POST /api/wecom/callback
  AES-256 解密 XML → 提取 userid + text
        │
        ▼（后台线程，不阻塞 HTTP 响应）
_handle_and_reply()
  └── _process_message()
        ├── 查找 / 创建用户（按 wecom_userid）
        ├── 查找 / 创建对话
        └── generate_enhanced_ai_response()
              │
              ▼
        [双模型路由]
        ├── 纯对话？→ FAST_MODEL（秒级，无工具）
        └── 含任务关键词？→ ReAct Loop（推理模型 + 工具调用）
              │
              ▼
        _dispatch_tool()  工具执行层
              │
              ▼
        AI 二次回复 → send_wecom_message()
```

### ReAct Agent 工具列表

| 工具名 | 功能 |
|--------|------|
| `add_task` | 创建任务，支持截止时间、优先级 |
| `manage_task` | 查询 / 更新 / 删除任务 |
| `add_schedule` | 添加日程到指定日期和时间槽 |
| `manage_schedule` | 查询 / 更新 / 删除日程 |
| `add_finance_record` | 记录收支流水 |
| `query_finance` | 查询账单、预算、统计 |
| `add_weekly_task` | 周表添加任务 |
| `manage_weekly_task` | 周表任务管理 |
| `query_weekly` | 查询周表状态 |
| `sync_knowledge` | 对话信息同步到知识库 |
| `search_web` | 网络搜索（可选） |

### 双模型路由逻辑

```python
# 消息含任务关键词（记、安排、添加、查询…）→ 推理模型
if _message_needs_tools(user_message):
    → MiniMax-M2.7（支持 Function Calling）

# 纯闲聊 → 快速模型
else:
    → MiniMax-M2.5-highspeed（无工具，秒级）
    # 若快速模型失败，自动降级到推理模型
```

---

## 核心模块说明

### app/utils/ai_process.py

ReAct Agent 神经中枢。

- `generate_enhanced_ai_response()` — 主入口，并行加载用户记忆和周表，执行双模型路由，最多 5 轮推理
- `_dispatch_tool()` — 工具路由分发，将 AI 的 tool_call 映射到实际执行函数
- `_build_system_prompt()` — 拼装系统提示（动态用户信息 + 缓存的静态规则块）

### app/providers/minimax.py

MiniMax 模型封装（OpenAI 兼容接口）。

- 支持 `model` 参数动态切换推理模型 / 快速模型
- 自动剥除 `<think>...</think>` 推理过程
- 客户端实例复用（模块级缓存）

### app/channels/wecom.py + wxcrypt.py

企业微信通信层。

- `get_access_token()` — 获取 access_token，内存缓存 1.5 小时
- `send_wecom_message(userid, content)` — 向指定成员发文本消息
- `wxcrypt.py` — AES-256-CBC 消息加解密，用于 Webhook 回调验签和解密

### app/extensions.py

APScheduler 定时任务注册，所有任务通过 `_ctx()` 包装注入 Flask app context（避免 "Working outside of application context" 错误）。

---

## 定时任务

| 任务 | 频率 | 功能 |
|------|------|------|
| `reminder_scan` | 每分钟 | 扫描即将到来的日程，提前推送企业微信提醒 |
| `overdue_scan` | 每天 00:05 | 将已逾期未完成任务标记为 `cancelled` |
| `deadline_reminder` | 每天 08:00 | 推送当日日程 + 近期截止任务早报 |
| `budget_check` | 每天 20:00 | 检查各分类预算使用率，超阈值推送预警 |
| `monthly_finance_report` | 每月 1 日 09:00 | 推送上月收支报告（收入/支出/结余/TOP3分类） |

---

## API 路由总览

### 认证 `/api/auth`

| 方法 | 路径 | 功能 |
|------|------|------|
| POST | `/register` | 注册 |
| POST | `/login` | 登录，返回 JWT |
| POST | `/logout` | 登出，令牌加入黑名单 |
| GET/PUT | `/profile` | 获取 / 更新用户资料 |
| POST | `/avatar` | 上传头像 |
| POST | `/change-password` | 修改密码 |

### 对话 `/api/conversation`

| 方法 | 路径 | 功能 |
|------|------|------|
| POST | `/` | 创建对话 |
| GET | `/` | 对话列表 |
| GET | `/<id>` | 对话详情 |
| POST | `/<id>/message` | 发消息，触发 ReAct Agent |
| DELETE | `/<id>` | 删除对话 |

### 企业微信 `/api/wecom`

| 方法 | 路径 | 功能 |
|------|------|------|
| GET | `/callback` | URL 验证（企业微信后台配置用） |
| POST | `/callback` | 接收消息，异步处理并回复 |

> 企业微信后台填写回调地址：`https://your-domain.com/api/wecom/callback`

### 任务 `/api/tasks`、技能 `/api/skills`、助手 `/api/assistants`

任务管理、技能管理、助手配置的标准 REST CRUD 接口。

### 周表 `/api/weekly`（禁止修改）

| 方法 | 路径 | 功能 |
|------|------|------|
| GET | `/state` | 获取周表完整状态 |
| POST | `/slot` | 设置时间槽任务 |
| POST | `/slot/complete` | 切换完成状态 |
| POST/DELETE/PUT | `/notifications/...` | 通知管理 |

---

## 数据库结构

```
users（用户）
  ├── conversations（对话）
  │     └── messages（消息）
  ├── tasks（任务）
  ├── schedules（日程）
  ├── finance_accounts（账户）
  ├── finance_records（收支流水）
  ├── finance_budgets（预算）
  ├── finance_goals（财务目标）
  ├── push_configs（推送配置）
  ├── skills（技能）
  ├── assistants（助手配置）
  ├── weekly_tasks（周表任务）
  │     └── weekly_schedules（周表日程）
  └── weekly_notifications（周表通知）

token_blocklist（JWT 黑名单，独立表）

facts / entities / fact_entities（知识事实图谱）

MongoDB: user_{id}_knowledge（用户知识库，按用户隔离）
```

---

## 敏感文件说明

以下文件包含敏感信息，**禁止提交到 Git**：

- `.env` — API 密钥、数据库密码、企业微信凭证
- `instance/wenxin.db` — SQLite 数据库，含用户数据
- `uploads/` — 用户上传的文件

`.gitignore` 应包含：

```gitignore
.env
instance/
*.db
uploads/
__pycache__/
*.pyc
.venv/
```

---

## 许可证

本项目仅供学习和研究使用。
