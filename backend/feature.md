# Wenxin Backend 迭代计划

## 项目目标

打造一个以个人为中心的 AI 助手系统，三大核心能力：

1. **时间管理助手**：不只是周表，支持长期规划、重复任务、deadline 追踪、主动提醒
2. **个人专属知识库**：记录用户所有信息，语义检索，主动召回，形成真正的"第二大脑"
3. **决策助手**：基于用户画像和历史记忆，提供有依据的决策支持

同时完成架构升级：类 OpenClaw 架构，支持多渠道接入（企业微信等）、可插拔工具技能、自定义助手、主动推送，AI 服务迁移至 MiniMax。

---

## 现状评估（已更新）

### 架构现状

| 模块 | 现状 |
|---|---|
| AI 模型 | ✅ MiniMax（主力）+ DashScope（图片 OCR 备用） |
| 工具系统 | ✅ 16 个工具，数据库动态加载，支持 HTTP/workflow 自定义技能 |
| 接入渠道 | ✅ HTTP API + 企业微信 AI Bot WebSocket + 飞书 WebSocket/Webhook 双模式 |
| 文件处理 | ✅ 图片/PDF/DOCX/XLSX/PPTX 读取 + Excel/Word/CSV 生成 |
| 记忆检索 | ✅ UserMemory（用户画像+AI笔记）+ FactStore（结构化事实库，trust_score） |
| 主动推送 | ✅ APScheduler 定时扫描，企业微信/飞书推送提醒 |
| 助手配置 | ✅ 自定义助手系统，独立 system_prompt + 技能白名单 |

### 三大目标完成度

| 目标 | 完成度 | 说明 |
|---|---|---|
| 时间管理 | ✅ 95% | 长期任务/重复规则/deadline/主动提醒均已实现，待完善向量检索 |
| 个人知识库 | ✅ 85% | UserMemory + FactStore + 自动事实提取，向量语义检索未接入 |
| 决策助手 | ❌ 10% | decisions 表和决策工具尚未实现 |
| 财务管理 | ❌ 25% | 数据仍混在 UserInfo 表，无账户/预算/分析体系 |

---

## 目标架构

```
聊天渠道层        HTTP API / 企业微信 AI Bot WS / 飞书 WS+Webhook  ✅
                          ↓
渠道适配层        统一消息格式（ChannelAdapter）                      ✅
                          ↓
Gateway 中枢      会话管理 / 任务队列 / 定时调度                      ✅
                          ↓
Agent 引擎        动态助手配置 + 动态技能加载（现有 ReAct 升级）       ✅
                          ↓
模型提供商层      MiniMax / Claude / OpenAI（可配置切换）              ✅
                          ↓
工具执行层        内置工具 / HTTP 工具 / 文件工具                      ✅
                          ↓
存储层            MySQL / MongoDB / 向量检索（向量检索待接入）
```

---

## ✅ 阶段一：模型提供商抽象 【已完成】

**优先级：P0 — 其他所有阶段的前置条件**

### 目标

将 AI 模型调用从 DashScope SDK 解耦，换模型只改配置文件，业务代码零修改。

### 新增目录结构

```
app/providers/
  __init__.py
  base.py            # ModelProvider 抽象接口
  minimax.py         # MiniMax 实现（主力）
  dashscope.py       # 通义千问（保留备用）
  openai_compat.py   # 通用 OpenAI 格式适配器
```

### ModelProvider 接口规范

```python
class ModelProvider:
    def chat(messages, tools=None, stream=False) -> (reply_text, tool_calls)
    def embed(text) -> List[float]          # 向量化（阶段七用）
    def vision(image_path, prompt) -> str   # 图片理解
```

### MiniMax 接入参数

| 参数 | 值 |
|---|---|
| API 地址 | `https://api.minimaxi.com/v1/` |
| 认证头 | `Authorization: Bearer {MINIMAX_API_KEY}` |
| URL 参数 | `?GroupId={MINIMAX_GROUP_ID}` |
| 主力模型 | `MiniMax-Text-01` |
| 图片格式 | OpenAI Vision 格式（base64） |
| Function Calling | OpenAI 兼容，`TOOLS_SPEC` 无需改动 |

### 配置变更

**.env 新增：**
```
MINIMAX_API_KEY=your_key
MINIMAX_GROUP_ID=your_group_id
MODEL_PROVIDER=minimax
```

**.env 废弃（保留备用）：**
```
DASHSCOPE_API_KEY=（暂不删除，切换回 Qwen 时使用）
```

### 改动范围

| 文件 | 改动内容 |
|---|---|
| `app/config.py` | 新增 MiniMax 配置项，新增 `MODEL_PROVIDER` 开关 |
| `app/utils/ai_process.py` | `generate_enhanced_ai_response` 内部替换模型调用，其余逻辑不动 |
| `app/utils/ai_process.py` | `process_image_with_ai` 替换为 MiniMax Vision |

### 不改动

- `TOOLS_SPEC` 定义（格式已兼容）
- `_dispatch_tool` 及所有执行函数
- 所有路由文件

---

## ✅ 阶段二：渠道适配层 【已完成 — 超出原计划】

**优先级：P1 — 企业微信接入的前置条件**

> **实现说明**：原计划为企业微信 Webhook 回调模式，实际改用更优的 **AI Bot WebSocket 长连接**（无需公网域名，无 5s 超时限制），并额外实现了**飞书 WebSocket + Webhook 双模式**。

### 目标

将"消息来源"与"Agent 处理逻辑"解耦，新增渠道无需修改 Agent 代码。

### 新增目录结构

```
app/channels/
  __init__.py
  base.py            # ChannelAdapter 抽象接口
  http_api.py        # 现有 HTTP API 适配（迁移自 conversation.py）
  wecom.py           # 企业微信适配
```

### 统一内部消息格式

**入站（IncomingMessage）：**

| 字段 | 类型 | 说明 |
|---|---|---|
| `channel` | str | `"http"` / `"wecom"` / `"feishu"` |
| `user_id` | int | 系统内部 user_id |
| `channel_user_id` | str | 渠道侧用户 ID（企业微信 userid 等） |
| `content` | str | 消息文本 |
| `content_type` | str | `"text"` / `"image"` / `"file"` / `"voice"` |
| `file_path` | str \| None | 本地文件路径（下载后） |
| `conversation_id` | int \| None | 关联对话 ID |

**出站（OutgoingMessage）：**

| 字段 | 类型 | 说明 |
|---|---|---|
| `channel` | str | 目标渠道 |
| `channel_user_id` | str | 接收方渠道 ID |
| `content` | str | 消息内容 |
| `msg_type` | str | `"text"` / `"markdown"` / `"card"` |

### 企业微信适配详细设计

**接收侧路由：**

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | `/api/wecom/callback` | 企业微信 Token 验证（首次配置） |
| POST | `/api/wecom/callback` | 接收用户消息（AES-256-CBC 解密） |

**支持的消息类型：**
- `text`：文字消息 → 直接进 Agent
- `image`：图片 → 下载到 `uploads/` → 走图片处理流程
- `file`：文件 → 下载到 `uploads/` → 按类型处理（阶段六）
- `voice`：语音 → 语音识别转文字 → 进 Agent
- `event`：事件（关注/取消关注等）

**发送侧封装：**
```python
send_wecom_message(to_user, content, msg_type="text")
  → 自动获取/刷新 access_token（缓存 1.5 小时）
  → POST qyapi.weixin.qq.com/cgi-bin/message/send
```

**消息加密：**
- 引入官方 `WXBizMsgCrypt.py`（Python 版）
- 处理 AES 解密 + 签名验证
- 防重放：用 `MsgId` 做幂等去重

**用户映射：**
- `users` 表新增 `wecom_userid` 列
- 首次收到消息时自动创建/关联用户

### 数据库变更

```sql
ALTER TABLE users ADD COLUMN wecom_userid VARCHAR(64) UNIQUE;
```

---

## ✅ 阶段三：工具插件化 【已完成】

**优先级：P1**

### 目标

工具定义从代码迁移到数据库，支持动态加载、用户级开关、自定义 HTTP 工具。

### 新增数据库表

**skills（技能定义表）：**

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | INT PK | |
| `name` | VARCHAR(64) UNIQUE | 工具名，对应 Function Calling 的 `name` |
| `display_name` | VARCHAR(64) | 展示名（前端显示） |
| `description` | TEXT | 给 AI 看的描述（影响 AI 调用决策） |
| `parameters_schema` | JSON | 参数定义，OpenAI Function Calling 格式 |
| `executor_type` | ENUM | `builtin` / `http` / `shell`（预留） |
| `executor_ref` | VARCHAR(255) | builtin: 函数名；http: URL |
| `icon` | VARCHAR(255) | 图标 |
| `category` | VARCHAR(32) | `productivity` / `finance` / `communication` / `custom` |
| `is_system` | BOOL | 系统预置，不可删除 |
| `creator_user_id` | INT FK | 用户自建时的归属 |
| `created_at` | DATETIME | |

**user_skills（用户技能开关表）：**

| 字段 | 类型 | 说明 |
|---|---|---|
| `user_id` | INT FK | |
| `skill_id` | INT FK | |
| `is_enabled` | BOOL | 是否开启 |
| `custom_config` | JSON | 用户级配置（如 HTTP 工具的 API Key） |

### 现有 7 个工具迁移计划

| 工具名 | executor_type | category |
|---|---|---|
| `add_weekly_task` | builtin | productivity |
| `manage_weekly_task` | builtin | productivity |
| `query_long_term_memory` | builtin | productivity |
| `store_to_long_term_memory` | builtin | productivity |
| `sync_knowledge` | builtin | productivity |
| `record_finance` | builtin | finance |
| `query_comprehensive_info` | builtin | productivity |

### 新增工具（阶段二完成后）

| 工具名 | executor_type | 功能 |
|---|---|---|
| `send_wecom_message` | builtin | 通过企业微信发消息 |
| `get_wecom_contacts` | builtin | 获取企业微信通讯录 |

### 动态 TOOLS_SPEC 构建流程

```
请求到来（携带 user_id）
  → 查 user_skills WHERE user_id=X AND is_enabled=true
  → JOIN skills 拿 name / description / parameters_schema
  → 动态组装 tools 列表
  → 传给 ModelProvider.chat(messages, tools=动态列表)
```

### HTTP 技能执行器规范

```
用户配置一个 HTTP 技能：
  display_name: "查快递"
  executor_type: http
  executor_ref: "https://api.example.com/express"
  parameters_schema: {"tracking_no": {"type": "string"}}

执行时：
  POST executor_ref
  Body: AI 传来的参数 JSON
  返回值：作为 Observation 传回给 AI
```

### 新增路由

```
GET    /api/skills              获取可用技能列表
POST   /api/skills              创建自定义 HTTP 技能
DELETE /api/skills/<id>         删除自定义技能
GET    /api/skills/user         获取当前用户已开启的技能
PUT    /api/skills/user/<id>    开启/关闭某技能
```

---

## ✅ 阶段四：自定义助手系统 【已完成】

**优先级：P2**

### 目标

不同场景使用不同助手，System Prompt 和技能组合可配置，对话可绑定助手。

### 新增数据库表

**assistants（助手定义表）：**

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | INT PK | |
| `user_id` | INT FK | 归属用户（NULL 为系统预置） |
| `name` | VARCHAR(64) | 助手名称 |
| `avatar` | VARCHAR(255) | 头像 |
| `description` | TEXT | 助手简介（用户看） |
| `system_prompt` | TEXT | 给 AI 的人设描述 |
| `enabled_skill_ids` | JSON | 该助手开启的技能 ID 列表 |
| `model_provider` | VARCHAR(32) | 可覆盖全局模型配置（NULL 用全局） |
| `is_default` | BOOL | 是否为默认助手 |
| `is_system` | BOOL | 系统预置 |

**conversations 表变更：**

```sql
ALTER TABLE conversations ADD COLUMN assistant_id INT;
```

### 系统预置助手

| 助手名 | 技能组合 | 定位 |
|---|---|---|
| 问心助手（默认） | 全部技能 | 通用助手 |
| 日程秘书 | 周表三件套 | 专注日程管理 |
| 财务管家 | record_finance + query | 专注收支记录 |
| 企业微信助手 | wecom 技能组 | 企业内部沟通 |

### 新增路由

```
GET    /api/assistants          获取助手列表
POST   /api/assistants          创建自定义助手
PUT    /api/assistants/<id>     修改助手
DELETE /api/assistants/<id>     删除助手
POST   /api/conversation        创建对话时支持传 assistant_id
```

---

## ✅ 阶段五：Gateway 中枢 + 主动推送 【已完成】

**优先级：P2**

### 目标

统一消息调度，支持定时提醒和系统主动推送。

### 技术方案

引入 `Flask-APScheduler`，集成到 `app/__init__.py`。

### 定时任务列表

| 任务 | 触发频率 | 功能 |
|---|---|---|
| `reminder_scan` | 每 1 分钟 | 扫描 30 分钟内的 WeeklySchedule，通过对应渠道发提醒 |
| `wecom_token_refresh` | 每 90 分钟 | 刷新企业微信 access_token 缓存 |
| `memory_consolidation` | 每天 03:00 | 把近期对话重要信息归纳写入长期记忆 |

### 新增数据库表

**push_configs（推送配置表）：**

| 字段 | 类型 | 说明 |
|---|---|---|
| `user_id` | INT FK | |
| `channel` | VARCHAR(32) | `"wecom"` / `"http_webhook"` |
| `channel_user_id` | VARCHAR(64) | 推送目标（企业微信 userid 等） |
| `reminder_advance_minutes` | INT | 提前提醒分钟数，默认 30 |
| `is_enabled` | BOOL | 是否启用推送 |

### 主动推送流程

```
reminder_scan 触发
  → 查 WeeklySchedule：slot 对应时间在 (now, now+30min) 内
  → 找到对应 user_id
  → 查 push_configs 拿推送渠道和目标
  → 调对应 ChannelAdapter.send()
  → 记录推送日志（避免重复推送）
```

---

## ✅ 阶段六：文件处理扩展 【已完成】

**优先级：P2**

> **实现说明**：`app/utils/file_reader.py` 支持图片/PDF/DOCX/XLSX/PPTX 读取；`app/utils/file_generator.py` 支持 AI 回复内嵌 `[[GEN_FILE:...]]` 标记生成 Excel/Word/CSV/TXT 文件并作为附件发送。PDF 提取库采用 PyMuPDF（非计划中的 pdfplumber，功能等价）。

### 目标

支持 PDF、Word、Excel 等文档类型，替换图片处理模型为 MiniMax Vision。

### 文件类型处理矩阵

| 文件类型 | 处理方式 | 依赖库 |
|---|---|---|
| `.jpg/.png/.webp` | base64 → MiniMax Vision | — |
| `.pdf` | pdfplumber 提取文本 → MiniMax 分析 | `pdfplumber` |
| `.docx` | python-docx 提取文本 → MiniMax 分析 | `python-docx` |
| `.xlsx/.csv` | openpyxl 转 Markdown 表格 → MiniMax 分析 | `openpyxl` / `pandas` |
| `.mp3/.wav/.m4a` | 语音识别转文字 → MiniMax 分析 | DashScope 语音 API |

### 企业微信文件下载流程

```
企业微信发来文件消息
  → 提取 media_id
  → 调企业微信"获取临时素材" API 下载
  → 保存至 uploads/{user_id}/{filename}
  → 按文件类型走上面的处理矩阵
  → 提取内容作为消息传给 Agent
```

### 改动范围

| 文件 | 改动内容 |
|---|---|
| `app/utils/ai_process.py` | 新增 `process_document_with_ai(file_path, file_type)` |
| `app/routes/process.py` | `/upload` 接口增加文件类型判断和分发 |
| `pyproject.toml` | 新增 `pdfplumber`、`python-docx`、`openpyxl` |

---

## ❌ 阶段七：记忆系统升级（向量检索）【未实现】

**优先级：P3**

### 目标

将 MongoDB 关键词搜索升级为语义向量检索，提升知识库召回准确率。

### 现状问题

```python
# 现有 search_knowledge 用的是关键词匹配
{"$regex": query, "$options": "i"}
# 搜"团队会议"找不到"小组周会"
```

### 方案选型

| 方案 | 优点 | 缺点 | 适用场景 |
|---|---|---|---|
| MongoDB Atlas Vector Search | 无需新增服务 | 需要 Atlas 云版 | 已用 MongoDB Atlas |
| Qdrant（自托管） | 轻量、性能好 | 多一个服务 | 自托管 MongoDB |
| pgvector | 合并到 PostgreSQL | 需换数据库 | 新项目 |

**推荐：Qdrant 自托管**（与现有 MongoDB 并存，Docker 一键启动）

### 向量化流程

```
存储知识项时：
  内容文本 → MiniMax Embeddings API → 向量
  向量 + 元数据 → 写入 Qdrant
  同时保留 MongoDB 原有存储（双写）

检索时：
  查询文本 → MiniMax Embeddings API → 查询向量
  Qdrant 余弦相似度检索 Top-K
  结果返回给 AI 作为上下文
```

### 记忆分层设计（参考 OpenClaw）

| 层级 | 存储 | 内容 | 生命周期 |
|---|---|---|---|
| 会话记忆 | MySQL messages 表 | 完整对话历史 | 对话存续期间 |
| 工作记忆 | 内存 context | 当前 context window | 单次请求 |
| 长期记忆 | MongoDB + Qdrant | 知识库、重要信息 | 永久 |
| 永久记忆 | Markdown 文件 | 用户画像、偏好摘要 | 永久，定期更新 |

---

## 改动文件全景

### 新增目录和文件

```
app/providers/
  __init__.py
  base.py
  minimax.py          ← 阶段一
  dashscope.py
  openai_compat.py

app/channels/
  __init__.py
  base.py
  http_api.py         ← 阶段二
  wecom.py

app/routes/
  wecom.py            ← 阶段二（企业微信 webhook）
  skills.py           ← 阶段三
  assistants.py       ← 阶段四
  tasks.py            ← 阶段八（任务 / 日程管理）
  finance.py          ← 阶段十一（财务模块重建）
  profile.py          ← 阶段九（用户画像）
  decisions.py        ← 阶段十（决策记录）
  knowledge.py        ← 阶段九（知识库管理）
```

### 改动文件

```
app/config.py              ← 阶段一：加 MiniMax / WeCom 配置
app/extensions.py          ← 阶段五：加 APScheduler
app/utils/ai_process.py    ← 阶段一：替换模型调用；阶段三：动态 TOOLS_SPEC
                              阶段九：主动记忆召回注入 System Prompt
app/models/user_info.py    ← 阶段二：加 wecom_userid；阶段四：加 assistant_id
                              阶段九：加 importance / source 字段
app/routes/conversation.py ← 阶段二：接入渠道适配层；阶段四：接入助手系统
app/routes/process.py      ← 阶段六：多文件类型支持
app/routes/chart.py        ← 阶段十一：修复 JWT 认证漏洞，重建财务图表接口
pyproject.toml             ← 各阶段：新增依赖
```

### 新增数据库表汇总

```
阶段八：tasks / schedules
阶段九：user_profiles / knowledge_tags / user_info_tags
阶段十：decisions
阶段十一：finance_records / finance_accounts / finance_budgets / finance_goals
```

### 禁止改动

```
app/routes/weekly.py       ← 前端直接依赖，接口结构冻结
```

---

## 依赖变更汇总

### 新增依赖

```toml
# 阶段一
openai = ">=1.0.0"           # MiniMax OpenAI 兼容调用

# 阶段二
requests = ">=2.31.0"        # 企业微信 API 调用（可能已有）
pycryptodome = ">=3.18.0"    # 企业微信消息 AES 解密

# 阶段五
flask-apscheduler = ">=1.13"

# 阶段六
pdfplumber = ">=0.10.0"
python-docx = ">=1.1.0"
openpyxl = ">=3.1.0"

# 阶段七（可选）
qdrant-client = ">=1.7.0"
```

### 废弃依赖

```toml
dashscope    # 阶段一完成后可移除，建议保留至完整回归测试通过
```

---

## 环境变量变更汇总

### 新增

```env
# 阶段一：MiniMax
MINIMAX_API_KEY=
MINIMAX_GROUP_ID=
MODEL_PROVIDER=minimax

# 阶段二：企业微信
WECOM_CORPID=
WECOM_CORPSECRET=
WECOM_AGENT_ID=
WECOM_TOKEN=
WECOM_ENCODING_AES_KEY=

# 阶段七：向量库（可选）
QDRANT_URL=
```

### 废弃（暂保留）

```env
DASHSCOPE_API_KEY=   # 切换完成后删除
```

---

## 优先级总览

| 阶段 | 内容 | 优先级 | 状态 |
|---|---|---|---|
| 阶段一 | MiniMax 模型接入 | P0 | ✅ 已完成 |
| 阶段二 | 企业微信渠道接入（+飞书） | P1 | ✅ 已完成（超出原计划）|
| 阶段三 | 工具插件化 | P1 | ✅ 已完成 |
| 阶段八 | 时间管理升级（长期规划）| P1 | ✅ 已完成 |
| 阶段九 | 知识库增强 + 用户画像 | P1 | ✅ 已完成（方案不同）|
| 阶段四 | 自定义助手系统 | P2 | ✅ 已完成 |
| 阶段五 | Gateway + 主动推送 | P2 | ✅ 已完成 |
| 阶段六 | 多文件类型处理 | P2 | ✅ 已完成 |
| 阶段十 | 决策助手 | P2 | ❌ 未实现 |
| 阶段十一 | 财务模块重建 | P2 | ❌ 未实现 |
| 阶段七 | 向量检索升级 | P3 | ❌ 未实现 |

---

---

## ✅ 阶段八：时间管理升级 【已完成】

**优先级：P1 — 核心目标之一**

### 现有问题

```
WeeklySchedule 只有 day_index（0-6），没有具体日期
→ 所有安排都是"本周"，跨周无法规划
→ 没有重复任务、没有 deadline、没有优先级
```

### 新增数据库表

**tasks（任务总表，替代 WeeklyTask 作为长期任务管理）：**

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | INT PK | |
| `user_id` | INT FK | |
| `title` | VARCHAR(255) | 任务标题 |
| `description` | TEXT | 详细描述 |
| `category` | VARCHAR(32) | 工作 / 个人 / 学习 / 健康 / 财务 |
| `priority` | TINYINT | 1=低 2=中 3=高 4=紧急 |
| `status` | ENUM | `todo` / `in_progress` / `done` / `cancelled` |
| `deadline` | DATETIME | 截止时间 |
| `estimated_minutes` | INT | 预估耗时（分钟） |
| `is_recurring` | BOOL | 是否重复任务 |
| `recur_rule` | JSON | 重复规则（每天/每周X/每月X日） |
| `recur_end_date` | DATE | 重复结束日期 |
| `created_at` | DATETIME | |
| `updated_at` | DATETIME | |

**schedules（日程表，升级自 WeeklySchedule，绑定具体日期）：**

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | INT PK | |
| `user_id` | INT FK | |
| `task_id` | INT FK | 关联任务（可为空，纯日程块） |
| `title` | VARCHAR(255) | 日程标题（无关联任务时用） |
| `actual_date` | DATE | 具体日期（替代 day_index） |
| `slot_index` | INT | 时间槽（0-18，兼容现有）|
| `start_time` | TIME | 精确开始时间（可选，扩展用） |
| `end_time` | TIME | 精确结束时间（可选） |
| `completed` | BOOL | 完成状态 |
| `color` | VARCHAR(32) | 颜色 |

> **注意**：现有 `weekly_tasks` / `weekly_schedules` 表保留，`weekly.py` 接口不动，新表并行运行供长期规划使用。

### 重复任务规则示例

```json
{ "type": "daily" }
{ "type": "weekly", "weekdays": [0, 2, 4] }
{ "type": "monthly", "day": 1 }
```

### 新增 AI 工具

| 工具名 | 功能 |
|---|---|
| `add_task` | 新建任务，支持 deadline / 优先级 / 重复规则 |
| `query_tasks` | 查询任务列表（按状态/优先级/截止日期筛选） |
| `update_task_status` | 更新任务状态（完成/取消/进行中） |
| `get_upcoming_deadlines` | 查询近 N 天内的 deadline |

### 新增定时任务

| 任务 | 触发时间 | 功能 |
|---|---|---|
| `deadline_reminder` | 每天 08:00 | 推送今日 deadline 清单 |
| `overdue_scan` | 每天 00:05 | 扫描逾期未完成任务，标记并通知 |
| `recurring_task_gen` | 每天 00:10 | 根据重复规则自动生成次日日程 |

### 新增路由

```
GET  /api/tasks              获取任务列表（支持筛选）
POST /api/tasks              创建任务
PUT  /api/tasks/<id>         更新任务
DELETE /api/tasks/<id>       删除任务
GET  /api/schedules          获取日历视图（按日期范围）
POST /api/schedules          手动添加日程块
```

### 验收标准

- 说"下个月15号提醒我交报告"，任务正确绑定到具体日期
- 说"每周一早上九点健身"，系统自动生成未来数周的日程
- deadline 前一天收到提醒推送
- 日历视图可查看任意日期范围的安排

---

## ✅ 阶段九：知识库增强 + 用户画像 【已完成（方案不同）】

**优先级：P1 — 核心目标之一**

> **实现说明**：未建 `user_profiles` 独立表，改用 Hermes 风格的两套系统实现同等功能，设计更灵活：
> - `UserMemory`（`store_type='user'`）→ 用户画像，对应计划中的 `basic_info/preferences/goals`
> - `UserMemory`（`store_type='memory'`）→ AI 观察笔记，对应 `summary`
> - `FactStore`（`user_facts` 表）→ 结构化事实库，支持 trust_score 衰减和实体关联检索
> - 会话结束后自动事实提取（`auto_extract_facts`），对齐 Hermes `on_session_end`
> - `search_history` 工具实现跨会话历史检索
> - 向量语义检索（Qdrant）尚未接入，仍为 MySQL FULLTEXT

### 现有问题

```
1. MongoDB search_knowledge 用 $text 关键词匹配
   → 语义相近但词汇不同的内容检索不到

2. 每次对话 AI 不知道用户背景
   → 决策建议缺乏个性化依据

3. 信息条目孤立，没有标签和关联
   → 无法形成知识网络
```

### 新增数据库表

**user_profiles（用户画像表）：**

| 字段 | 类型 | 说明 |
|---|---|---|
| `user_id` | INT FK PK | |
| `basic_info` | JSON | 姓名/职业/城市/年龄段等基础信息 |
| `preferences` | JSON | 偏好：作息时间/工作风格/饮食习惯等 |
| `goals` | JSON | 长期目标列表（职业/健康/财务/学习） |
| `relationships` | JSON | 重要关系人（上司/家人/合作方） |
| `constraints` | JSON | 约束条件（预算限制/时间限制等） |
| `summary` | TEXT | AI 自动生成的用户摘要（定期更新） |
| `updated_at` | DATETIME | |

**knowledge_tags（知识标签表）：**

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | INT PK | |
| `user_id` | INT FK | |
| `name` | VARCHAR(64) | 标签名 |

**user_info_tags（信息项-标签关联表）：**

| 字段 | 类型 | 说明 |
|---|---|---|
| `user_info_id` | INT FK | |
| `tag_id` | INT FK | |

**UserInfo 表补充字段：**

```sql
ALTER TABLE user_infos ADD COLUMN importance TINYINT DEFAULT 2;  -- 1低 2中 3高
ALTER TABLE user_infos ADD COLUMN source VARCHAR(32);            -- 来源：chat/upload/wecom
ALTER TABLE user_infos ADD COLUMN vector_id VARCHAR(64);         -- 向量库 ID（已有，确认使用）
```

### 知识分类扩展

现有 4 类扩展为：

| 分类 | 说明 |
|---|---|
| `work` | 工作相关 |
| `finance` | 财务相关 |
| `meeting` | 会议/约定 |
| `temporary` | 临时事项 |
| `health` | 健康/运动 |
| `learning` | 学习/成长 |
| `relationship` | 人际关系 |
| `decision` | 决策记录 |
| `general` | 通用 |

### 主动记忆召回机制

每次请求前，在 System Prompt 中注入两部分内容：

```
1. 用户画像摘要（user_profiles.summary）
   → AI 知道"你是谁"

2. 相关记忆检索（向量检索 Top-3）
   → AI 知道"你之前说过什么相关的"
```

实现方式：
```
generate_enhanced_ai_response 调用前：
  → 查 user_profiles 拿用户摘要
  → 用当前消息做向量检索，拿 Top-3 相关记忆
  → 注入 System Prompt
```

### 用户画像自动更新

```
定时任务 profile_update（每天 03:30）：
  → 取最近 7 天对话内容
  → AI 提取新的偏好/目标/关系信息
  → 合并更新 user_profiles
  → 重新生成 summary
```

### 新增 AI 工具

| 工具名 | 功能 |
|---|---|
| `update_user_profile` | 更新用户画像中的某个字段 |
| `search_memory` | 语义搜索知识库（替代现有关键词搜索） |
| `tag_knowledge` | 给知识条目打标签 |

### 新增路由

```
GET  /api/profile            获取用户画像
PUT  /api/profile            更新用户画像字段
GET  /api/knowledge          获取知识库列表（支持标签/分类筛选）
POST /api/knowledge/tags     创建标签
```

### 验收标准

- 问"我之前说过我喜欢什么运动"，AI 能从知识库召回正确答案
- 说"我是一名产品经理，喜欢早起"，AI 下次对话开始时已知道这些
- 用户画像每天自动更新，summary 反映近期变化
- 语义相关内容（如"小组周会"和"团队例会"）可被同一查询检索到

---

## ❌ 阶段十：决策助手 【未实现】

**优先级：P2**

### 现有问题

```
AI 每次对话都是"第一次认识你"
→ 没有用户画像（阶段九解决）
→ 没有历史决策记录
→ 没有结构化决策框架
→ 建议缺乏依据
```

### 新增数据库表

**decisions（决策记录表）：**

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | INT PK | |
| `user_id` | INT FK | |
| `title` | VARCHAR(255) | 决策标题（如"是否换工作"） |
| `context` | TEXT | 决策背景描述 |
| `options` | JSON | 选项列表，每项含标题/优点/缺点 |
| `chosen_option` | VARCHAR(255) | 最终选择 |
| `reasoning` | TEXT | 决策理由 |
| `outcome` | TEXT | 事后复盘结果（可为空） |
| `status` | ENUM | `pending` / `decided` / `reviewed` |
| `decided_at` | DATETIME | |
| `created_at` | DATETIME | |

### 决策助手的工作流程

```
用户说"我在考虑要不要换工作"
  ↓
AI 调用 start_decision() 工具
  → 创建 decision 记录
  → 检索相关历史记忆（工作偏好/财务状况/职业目标）
  → 注入用户画像
  ↓
AI 主动提问补全决策信息：
  → "你目前的薪资满意吗？"
  → "新机会的方向是什么？"
  ↓
AI 生成结构化分析：
  选项A：留下  优点/缺点
  选项B：离职  优点/缺点
  综合建议（基于用户目标和约束）
  ↓
用户确认决策后调用 record_decision()
  → 保存到 decisions 表
  → 关联相关知识条目（category='decision'）
```

### 新增 AI 工具

| 工具名 | 功能 |
|---|---|
| `start_decision` | 创建决策记录，开始结构化决策流程 |
| `record_decision` | 保存最终决策及理由 |
| `review_decision` | 事后复盘，记录决策结果 |
| `query_past_decisions` | 查询历史决策（"我上次怎么决定的"） |

### 决策上下文注入

做决策时，AI 自动拉取：

```
1. 用户画像（goals / constraints / preferences）
2. 相关历史决策（向量检索）
3. 相关财务数据（如果涉及钱）
4. 相关日程信息（如果涉及时间）
```

### 新增路由

```
GET  /api/decisions           获取决策列表
GET  /api/decisions/<id>      获取决策详情
PUT  /api/decisions/<id>      更新决策（复盘结果）
```

### 验收标准

- 说"帮我分析一下要不要买房"，AI 能结合用户财务数据和目标给出有依据的建议
- 决策记录可查询，说"我之前怎么决定换工作的"能召回历史
- 事后可以对决策进行复盘，记录实际结果

---

## ❌ 阶段十一：财务模块重建 【未实现】

**优先级：P2**

### 现有问题

```
1. 财务数据存在 UserInfo 表（category='finance'），和其他信息混在一起
   → 无法做精细的财务查询和分析

2. 只有金额和日期，没有账户/子分类/预算

3. chart.py 接口没有 JWT 认证（安全漏洞），逻辑空洞

4. 没有预算管理、财务目标、趋势分析
```

### 新增数据库表

**finance_records（财务流水表，独立于 UserInfo）：**

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | INT PK | |
| `user_id` | INT FK | |
| `title` | VARCHAR(255) | 交易标题 |
| `amount` | DECIMAL(12,2) | 金额（正=收入，负=支出） |
| `category` | VARCHAR(32) | 大类：收入/餐饮/交通/购物/娱乐/医疗/房租/学习/其他 |
| `sub_category` | VARCHAR(32) | 细分（可选，如"餐饮-外卖"） |
| `account_id` | INT FK | 账户 |
| `transaction_date` | DATE | 交易日期 |
| `note` | TEXT | 备注 |
| `is_recurring` | BOOL | 是否固定收支 |
| `recur_rule` | JSON | 固定收支规则 |
| `receipt_image` | VARCHAR(255) | 小票图片路径 |
| `created_at` | DATETIME | |

**finance_accounts（账户表）：**

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | INT PK | |
| `user_id` | INT FK | |
| `name` | VARCHAR(64) | 账户名（现金/支付宝/招行储蓄卡） |
| `type` | ENUM | `cash` / `alipay` / `wechat` / `bank` / `investment` |
| `balance` | DECIMAL(12,2) | 当前余额（手动维护） |
| `color` | VARCHAR(32) | 颜色标识 |
| `is_default` | BOOL | 默认账户 |

**finance_budgets（预算表）：**

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | INT PK | |
| `user_id` | INT FK | |
| `category` | VARCHAR(32) | 预算分类 |
| `monthly_limit` | DECIMAL(12,2) | 月度预算上限 |
| `alert_threshold` | FLOAT | 预警阈值（默认 0.8，即 80% 时提醒） |
| `is_enabled` | BOOL | |

**finance_goals（财务目标表）：**

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | INT PK | |
| `user_id` | INT FK | |
| `title` | VARCHAR(255) | 目标名称（如"存够首付"） |
| `target_amount` | DECIMAL(12,2) | 目标金额 |
| `current_amount` | DECIMAL(12,2) | 当前进度 |
| `deadline` | DATE | 目标日期 |
| `status` | ENUM | `active` / `achieved` / `abandoned` |

### 收支分类体系

```
收入类：工资 / 兼职 / 投资收益 / 其他收入
支出类：
  生活必需：餐饮 / 超市 / 房租 / 水电
  交通出行：地铁 / 打车 / 加油
  购物消费：服装 / 数码 / 日用
  娱乐休闲：电影 / 旅行 / 游戏
  医疗健康：医院 / 药品 / 健身
  学习成长：书籍 / 课程 / 培训
  人际社交：餐请 / 礼品
  其他支出
```

### 新增 AI 工具

| 工具名 | 功能 |
|---|---|
| `record_finance_v2` | 记录财务流水（替代现有 record_finance，支持账户/子分类） |
| `query_finance_summary` | 查询收支汇总（按月/分类/账户） |
| `check_budget_status` | 查询预算执行情况 |
| `analyze_finance_trend` | 分析消费趋势（环比/同比） |
| `set_budget` | 设置分类月度预算 |

### 小票识别流程

```
用户上传小票图片
  → MiniMax Vision 识别
  → 提取：商家名称 / 金额 / 日期 / 商品明细
  → AI 自动归类（餐饮/购物等）
  → 调 record_finance_v2 写入
  → 返回确认信息给用户
```

### 定时任务

| 任务 | 触发时间 | 功能 |
|---|---|---|
| `budget_check` | 每天 20:00 | 检查各分类预算使用率，超 80% 推送提醒 |
| `monthly_finance_report` | 每月1日 09:00 | 推送上月收支报告 |
| `recurring_finance_gen` | 每天 00:15 | 根据固定收支规则自动记账 |

### 修复现有问题

```
chart.py 修复：
  → 所有接口加 @jwt_required()
  → user_id 从 JWT 获取，不从参数传入
  → 添加财务专属图表接口（月度收支柱状图/分类饼图）
```

### 新增路由

```
GET    /api/finance/records          获取流水列表
POST   /api/finance/records          新增流水
PUT    /api/finance/records/<id>     修改流水
DELETE /api/finance/records/<id>     删除流水
GET    /api/finance/summary          收支汇总（按月/分类）
GET    /api/finance/trend            趋势分析
GET    /api/finance/accounts         账户列表
POST   /api/finance/accounts         新增账户
GET    /api/finance/budgets          预算列表
POST   /api/finance/budgets          设置预算
GET    /api/finance/goals            财务目标列表
POST   /api/finance/goals            创建财务目标
PUT    /api/finance/goals/<id>       更新目标进度
```

### 验收标准

- 说"今天午饭花了35块"，AI 正确记入餐饮分类
- 拍小票上传，自动识别金额和分类
- 月底收到本月收支报告推送
- 餐饮支出超预算 80% 时收到提醒
- 查询"我这个月在娱乐上花了多少"，AI 给出准确数字和占比分析

---

## 各阶段验收标准

| 阶段 | 验收标准 | 状态 |
|---|---|---|
| 阶段一 | 发送消息，AI 正常回复，确认调用的是 MiniMax API | ✅ |
| 阶段一 | 图片上传，MiniMax Vision 正确识别内容 | ✅ |
| 阶段一 | Function Calling 工具（add_weekly_task 等）正常执行 | ✅ |
| 阶段二 | 企业微信发消息，后端正确接收并回复 | ✅ |
| 阶段二 | AI 回复通过企业微信发回用户手机 | ✅ |
| 阶段二 | HTTP API 原有功能不受影响 | ✅ |
| 阶段三 | 数据库新增技能记录，TOOLS_SPEC 动态生成 | ✅ |
| 阶段三 | 用户关闭某技能后，AI 不再调用该工具 | ✅ |
| 阶段三 | 自定义 HTTP 技能可正常被 AI 调用 | ✅ |
| 阶段四 | 创建对话时可指定助手，System Prompt 生效 | ✅ |
| 阶段四 | 不同助手的技能范围相互隔离 | ✅ |
| 阶段五 | WeeklySchedule 任务开始前 30 分钟收到企业微信提醒 | ✅ |
| 阶段六 | 上传 PDF/Word/Excel，AI 正确提取并分析内容 | ✅ |
| 阶段六 | AI 生成 Excel/Word 文件作为附件发送 | ✅ |
| 阶段七 | 语义相关但关键词不同的知识可被正确检索 | ❌ |
| 阶段八 | 跨周任务正确绑定具体日期，重复任务自动生成 | ✅ |
| 阶段八 | deadline 前收到提醒，逾期任务自动标记 | ✅ |
| 阶段九 | AI 主动召回相关历史记忆，回答有依据 | ✅ |
| 阶段九 | 用户画像自动更新，下次对话 AI 已知道用户背景 | ✅ |
| 阶段十 | 决策分析结合用户画像和历史数据，建议有依据 | ❌ |
| 阶段十 | 历史决策可查询和复盘 | ❌ |
| 阶段十一 | 财务流水按账户和子分类正确记录 | ❌ |
| 阶段十一 | 预算超支主动提醒，月度报告自动推送 | ❌ |
| 阶段十一 | 小票拍照上传自动识别记账 | ❌ |
