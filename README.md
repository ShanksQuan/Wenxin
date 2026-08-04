# 问心（Wenxin）

基于 ReAct Agent 的个人 AI 助手，通过企业微信接收消息，驱动 AI 完成任务管理、日程安排、知识库同步等功能。包含 Flask 后端服务和 Vue 3 前端管理界面。

---

## 仓库结构

```
wenxin/
├── backend/    # Flask 后端，AI Agent 核心 + REST API + 企业微信 Webhook
└── frontend/   # Vue 3 前端，任务/日程/财务/周表管理界面
```

---

## 技术栈

| 分类 | 技术 |
|------|------|
| 后端框架 | Flask 3.x |
| ORM | SQLAlchemy |
| 数据库 | SQLite（开发）/ MySQL（生产）+ MongoDB（知识库） |
| 认证 | JWT（Flask-JWT-Extended） |
| AI 服务 | MiniMax（主力 LLM，Function Calling）+ DashScope（图片 OCR） |
| AI 架构 | ReAct Agent + 双模型路由 |
| 消息通道 | 企业微信 Webhook |
| 定时任务 | APScheduler |
| 前端框架 | Vue 3 + Vite |
| UI 组件库 | Element Plus |
| 状态管理 | Pinia + Vuex |
| 图表 | ECharts |
| 包管理（后端） | uv |

---

## 快速开始

### 后端

```bash
cd backend

# 安装依赖
uv sync

# 配置环境变量
cp .env.example .env
# 编辑 .env，填写 API 密钥和企业微信配置

# 启动开发服务器
uv run python run.py

# 启动生产服务器
uv run gunicorn -w 2 -b 0.0.0.0:5000 run:app
```

首次启动自动建表。后续模型变更运行迁移脚本：

```bash
uv run python migrate_db.py
```

### 前端

```bash
cd frontend

# 安装依赖
pnpm install

# 启动开发服务器
pnpm dev

# 构建生产包
pnpm build
```

---

## 环境变量

参考 `backend/.env.example`，主要配置项：

```env
# 应用
SECRET_KEY=
DATABASE_URI=sqlite:///wenxin.db
MONGODB_URI=mongodb://...

# MiniMax（主力 AI）
MINIMAX_API_KEY=
MINIMAX_GROUP_ID=
MINIMAX_MODEL=MiniMax-M2.5
MINIMAX_FAST_MODEL=MiniMax-M2.5-highspeed

# DashScope（图片 OCR，可选）
DASHSCOPE_API_KEY=

# 企业微信 Webhook
WECOM_CORPID=
WECOM_CORPSECRET=
WECOM_AGENT_ID=
WECOM_TOKEN=
WECOM_ENCODING_AES_KEY=
```

企业微信后台回调地址填：`https://your-domain.com/api/wecom/callback`

---

## 后端项目结构

```
backend/
├── app/
│   ├── __init__.py          # 应用工厂，初始化扩展、注册蓝图、启动定时器
│   ├── config.py            # 环境配置（Dev / Prod）
│   ├── extensions.py        # Flask 扩展 + APScheduler 定时任务注册
│   ├── channels/
│   │   ├── wecom.py         # 企业微信：获取 access_token、发送消息
│   │   └── wxcrypt.py       # 企业微信消息 AES-256-CBC 加解密
│   ├── models/
│   │   ├── user_info.py     # SQLAlchemy 模型（用户、对话、任务、财务等）
│   │   ├── fact.py          # 知识事实图谱模型（Fact / Entity / FactEntity）
│   │   └── mongodb.py       # MongoDB 知识库管理器
│   ├── providers/
│   │   ├── base.py          # ModelProvider 抽象基类（chat / vision）
│   │   ├── minimax.py       # MiniMax 提供商（OpenAI 兼容接口，双模型路由）
│   │   └── dashscope.py     # DashScope 提供商（图片 OCR）
│   ├── routes/
│   │   ├── auth.py          # 认证：注册 / 登录 / 登出 / 资料
│   │   ├── conversation.py  # 对话管理，ReAct Agent 调用入口
│   │   ├── wecom.py         # 企业微信 Webhook：URL 验证 + 消息接收
│   │   ├── tasks.py         # 任务管理 REST 接口
│   │   ├── skills.py        # 技能管理 REST 接口
│   │   ├── assistants.py    # 助手配置 REST 接口
│   │   ├── weekly.py        # 周表管理
│   │   ├── process.py       # 信息上传（文本 / 图片）
│   │   ├── notifications.py # 通知管理
│   │   └── chart.py         # 图表数据
│   ├── scheduler/
│   │   └── jobs.py          # 定时任务（提醒扫描、逾期标记、财务报告）
│   └── utils/
│       ├── ai_process.py    # ReAct Agent 核心（双模型路由 + 工具调度）
│       ├── context_manager.py  # 对话上下文裁剪
│       ├── user_memory.py   # 用户记忆持久化
│       ├── fact_store.py    # 知识事实存取（trust_score 可信度评分）
│       ├── session_search.py   # 历史消息搜索
│       ├── file_generator.py   # 文件生成（从 AI 回复提取附件）
│       ├── file_reader.py   # 文件解析（PDF / DOCX / XLSX / PPTX）
│       ├── finance_card.py  # 财务卡片格式化
│       ├── time_utils.py    # 时间解析工具
│       └── client.py        # HTTP 客户端工具
├── migrate_db.py            # 数据库列补齐迁移脚本
├── run.py                   # 应用入口
├── pyproject.toml           # uv 依赖配置
└── .env.example             # 环境变量模板
```

---

## 核心架构

### 消息处理流程（企业微信）

```
企业微信用户发消息
        │
        ▼
POST /api/wecom/callback
  AES-256 解密 XML → 提取 userid + text
        │
        ▼（后台线程，不阻塞 HTTP 响应）
_handle_and_reply()
        │
        ▼
[双模型路由]
  ├── 纯对话 → 快速模型（秒级响应，无工具）
  └── 含任务关键词 → ReAct Loop（推理模型 + Function Calling，最多 5 轮）
        │
        ▼
  _dispatch_tool() 工具执行层
        │
        ▼
  AI 二次回复 → send_wecom_message()
```

### ReAct Agent 工具列表

| 工具 | 功能 |
|------|------|
| `add_task` | 创建任务，支持截止时间、优先级 |
| `manage_task` | 查询 / 更新 / 删除任务 |
| `add_schedule` | 添加日程 |
| `manage_schedule` | 查询 / 更新 / 删除日程 |
| `add_finance_record` | 记录收支流水 |
| `query_finance` | 查询账单、预算、统计 |
| `add_weekly_task` | 周表添加任务 |
| `manage_weekly_task` | 周表任务管理 |
| `query_weekly` | 查询周表状态 |
| `sync_knowledge` | 对话信息同步到知识库 |

### 双模型路由

```
消息含任务关键词（记、安排、添加、查询…）→ 推理模型（支持 Function Calling）
纯闲聊 → 快速模型（秒级，无工具），失败自动降级到推理模型
```

### 记忆体系

- **UserMemory**：用户画像与 AI 笔记，长期存储
- **FactStore**：结构化事实库，每条事实含 `trust_score` 可信度评分（0.0-1.0），自动提取命名实体建立关联索引
- **MongoDB 知识库**：用户上传文件 / 对话内容的语义检索库，按用户隔离

---

## 定时任务

| 任务 | 频率 | 功能 |
|------|------|------|
| `reminder_scan` | 每分钟 | 扫描即将到来的日程，提前推送企业微信提醒 |
| `overdue_scan` | 每天 00:05 | 将已逾期未完成任务标记为 `cancelled` |
| `deadline_reminder` | 每天 08:00 | 推送当日日程 + 近期截止任务早报 |
| `budget_check` | 每天 20:00 | 检查各分类预算使用率，超阈值推送预警 |
| `monthly_finance_report` | 每月 1 日 09:00 | 推送上月收支报告 |

---

## 数据库结构

```
users（用户）
  ├── conversations（对话）→ messages（消息）
  ├── tasks（任务）
  ├── schedules（日程）
  ├── finance_accounts / records / budgets / goals（财务）
  ├── push_configs（推送配置）
  ├── skills（技能）
  ├── assistants（助手配置）
  └── weekly_tasks / weekly_schedules / weekly_notifications（周表）

token_blocklist（JWT 黑名单）

facts / entities / fact_entities（知识事实图谱）

MongoDB: user_{id}_knowledge（用户知识库，按用户隔离）
```

---

## 前端项目结构

```
frontend/
├── src/
│   ├── api/         # Axios 封装，对应后端各模块接口
│   ├── components/  # 通用组件（AssistantPanel、ConversationHistory、InputArea 等）
│   ├── views/       # 页面视图（任务、日程、财务、周表、设置等）
│   ├── stores/      # Pinia 状态管理
│   ├── router/      # Vue Router 路由配置
│   └── utils/       # 工具函数
├── package.json
└── vite.config.js
```

---

## 注意事项

以下文件包含敏感信息，**禁止提交到 Git**：

- `backend/.env` — API 密钥、数据库密码、企业微信凭证
- `backend/instance/wenxin.db` — SQLite 数据库
- `backend/uploads/` — 用户上传文件

---

## 许可证

本项目仅供学习和研究使用。
