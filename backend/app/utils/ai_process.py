import json
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from app.utils.time_utils import get_current_weekday, get_current_time_str
from app.models.mongodb import mongo_manager
from datetime import datetime
import pytz


def _get_provider():
    """根据环境变量返回对应的 ModelProvider 实例"""
    provider_name = os.getenv('MODEL_PROVIDER', 'minimax')
    if provider_name == 'openai_compat':
        from app.providers.openai_compat import OpenAICompatProvider
        return OpenAICompatProvider()
    else:
        from app.providers.minimax import MiniMaxProvider
        return MiniMaxProvider()

# ============================================================
# 内置工具种子数据（用于首次初始化 skills 表）
# 格式与 OpenAI Function Calling 兼容
# ============================================================
_BUILTIN_SEEDS = [
    {
        "type": "function",
        "function": {
            "name": "add_weekly_task",
            "description": (
                "在用户周表中安排、添加或记录一个任务。"
                "当用户说'帮我安排'、'记到周表'、'添加任务'等时调用。"
                "day_index: 0=周一, 1=周二, ..., 6=周日，必须根据当前北京时间和用户说的'明天'/'后天'等相对时间计算。"
                "slot_index: 时间段编号(0-18)，对应如下时间段："
                "0=08:00-08:30, 1=08:30-09:00, 2=09:00-09:30, 3=09:30-10:00, "
                "4=10:00-10:30, 5=10:30-11:00, "
                "6=13:00-13:30, 7=13:30-14:00, 8=14:00-14:30, 9=14:30-15:00, "
                "10=15:00-15:30, 11=15:30-16:00, 12=16:00-16:30, 13=16:30-17:00, "
                "14=18:30-19:00, 15=19:00-19:30, 16=19:30-20:00, 17=20:00-20:30, 18=20:30-21:00。"
                "category: temporary|meeting|work|finance"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {
                        "type": "string",
                        "description": "任务标题，简洁明了，如'健身'、'团队会议'"
                    },
                    "day_index": {
                        "type": "integer",
                        "description": "星期几(0=周一, 1=周二, ..., 6=周日)，根据当前时间和用户描述计算"
                    },
                    "slot_index": {
                        "type": "integer",
                        "description": "时间段编号(0-18)"
                    },
                    "category": {
                        "type": "string",
                        "enum": ["temporary", "meeting", "work", "finance"],
                        "description": "任务类别"
                    },
                    "color": {
                        "type": "string",
                        "description": "任务颜色，十六进制格式，默认#EAD7FF"
                    }
                },
                "required": ["title", "day_index", "slot_index", "category"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "manage_weekly_task",
            "description": (
                "对周表任务进行增删改查操作。"
                "action: create=创建新任务, delete=删除任务, update=更新任务颜色/标题, clear_day=清空某天所有安排。"
                "当用户说'删除'、'取消'、'清空'、'放假'、'休息'某天的任务时使用 clear_day。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": ["create", "delete", "update", "clear_day"],
                        "description": "操作类型"
                    },
                    "title": {
                        "type": "string",
                        "description": "任务标题（create/delete/update时使用）"
                    },
                    "day_index": {
                        "type": "integer",
                        "description": "星期几(0-6)，clear_day时必填"
                    },
                    "color": {
                        "type": "string",
                        "description": "任务颜色（update时使用）"
                    }
                },
                "required": ["action"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "query_long_term_memory",
            "description": (
                "查询用户的历史记录或知识库。"
                "当用户问'我之前说过什么'、'上次的安排'、'帮我查一下'等历史信息时调用。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "查询关键词或问题"
                    }
                },
                "required": ["query"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "store_to_long_term_memory",
            "description": (
                "将重要信息存入长期记忆（优先写入MongoDB，失败时降级写入SQL）。"
                "当用户说'记住'、'保存这个'、'记下来'，或对话中有值得长期记录的信息时调用。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "content": {
                        "type": "string",
                        "description": "要存储的信息内容"
                    },
                    "title": {
                        "type": "string",
                        "description": "信息标题"
                    },
                    "category": {
                        "type": "string",
                        "enum": ["temporary", "meeting", "work", "finance", "general"],
                        "description": "信息分类"
                    }
                },
                "required": ["content", "title", "category"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "sync_knowledge",
            "description": (
                "同步用户信息到知识库。根据信息敏感度决定存储位置：敏感信息写入SQL UserInfo，一般知识写入MongoDB。"
                "当上传文本/图片内容需要入库时调用。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "items": {
                        "type": "array",
                        "description": "信息项列表",
                        "items": {
                            "type": "object",
                            "properties": {
                                "title": {"type": "string"},
                                "description": {"type": "string"},
                                "category": {
                                    "type": "string",
                                    "enum": ["temporary", "meeting", "work", "finance"]
                                },
                                "amount": {"type": "number"}
                            },
                            "required": ["title", "description", "category"]
                        }
                    }
                },
                "required": ["items"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "query_comprehensive_info",
            "description": (
                "综合检索用户信息，同时查询SQL历史消息和MongoDB向量数据（预留接口）。"
                "当用户需要全面了解某个话题时使用。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "查询条件"
                    },
                    "sources": {
                        "type": "array",
                        "items": {"type": "string", "enum": ["sql", "mongodb"]},
                        "description": "数据源，默认同时查询两者"
                    }
                },
                "required": ["query"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "add_task",
            "description": (
                "添加一个长期任务（支持 deadline、优先级、重复规则）。"
                "当用户说'帮我记一个任务'、'我要在某个日期前完成XX'、'每周/每天/每月做XX'时调用。"
                "所有时间必须是绝对格式 YYYY-MM-DD HH:MM，根据当前北京时间和用户说的'明天'/'下周'等计算。"
                "category: work|personal|study|health|finance。"
                "priority: 1=低, 2=中, 3=高, 4=紧急。"
                "重复任务示例：每天→{\"type\":\"daily\"}，每周一三五→{\"type\":\"weekly\",\"weekdays\":[0,2,4]}，每月1号→{\"type\":\"monthly\",\"day\":1}。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {
                        "type": "string",
                        "description": "任务标题"
                    },
                    "description": {
                        "type": "string",
                        "description": "任务详细描述（可选）"
                    },
                    "category": {
                        "type": "string",
                        "enum": ["work", "personal", "study", "health", "finance"],
                        "description": "任务分类"
                    },
                    "priority": {
                        "type": "integer",
                        "description": "优先级：1=低, 2=中, 3=高, 4=紧急",
                        "enum": [1, 2, 3, 4]
                    },
                    "deadline": {
                        "type": "string",
                        "description": "截止时间，绝对格式 YYYY-MM-DD HH:MM，如'2026-04-10 18:00'"
                    },
                    "estimated_minutes": {
                        "type": "integer",
                        "description": "预计完成时间（分钟，可选）"
                    },
                    "is_recurring": {
                        "type": "boolean",
                        "description": "是否为重复任务"
                    },
                    "recur_rule": {
                        "type": "object",
                        "description": "重复规则，仅 is_recurring=true 时填写。示例：{\"type\":\"daily\"}、{\"type\":\"weekly\",\"weekdays\":[0,2,4]}、{\"type\":\"monthly\",\"day\":1}"
                    },
                    "recur_end_date": {
                        "type": "string",
                        "description": "重复结束日期，YYYY-MM-DD（可选）"
                    }
                },
                "required": ["title", "category", "priority"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "query_tasks",
            "description": (
                "查询用户的任务列表，支持按状态、优先级、截止日期筛选。"
                "当用户问'我有哪些任务'、'有没有紧急的事情'、'近期要做什么'时调用。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "status": {
                        "type": "string",
                        "enum": ["todo", "in_progress", "done", "cancelled", "all"],
                        "description": "任务状态筛选，默认 all"
                    },
                    "priority": {
                        "type": "integer",
                        "enum": [1, 2, 3, 4],
                        "description": "按优先级筛选（可选）"
                    },
                    "days_ahead": {
                        "type": "integer",
                        "description": "查询未来N天内有 deadline 的任务（可选，如7表示近一周）"
                    },
                    "category": {
                        "type": "string",
                        "enum": ["work", "personal", "study", "health", "finance"],
                        "description": "按分类筛选（可选）"
                    },
                    "limit": {
                        "type": "integer",
                        "description": "最多返回条数，默认10"
                    }
                },
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "update_task_status",
            "description": (
                "更新任务状态（完成/取消/进行中/重新开始）。"
                "当用户说'XX任务完成了'、'取消这个任务'、'我在做XX'时调用。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "task_id": {
                        "type": "integer",
                        "description": "任务ID（从 query_tasks 结果中获取）"
                    },
                    "title": {
                        "type": "string",
                        "description": "任务标题（task_id 未知时用标题模糊匹配）"
                    },
                    "status": {
                        "type": "string",
                        "enum": ["todo", "in_progress", "done", "cancelled"],
                        "description": "新状态"
                    }
                },
                "required": ["status"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_upcoming_deadlines",
            "description": (
                "查询近N天内即将截止的任务，按 deadline 升序排列。"
                "当用户问'最近有什么截止日期'、'这周要完成什么'时调用。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "days": {
                        "type": "integer",
                        "description": "查询未来几天内的 deadline，默认7"
                    }
                },
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "memory",
            "description": (
                "将重要信息写入跨会话持久记忆。对话结束后这些信息仍然保留，下次对话会自动注入 system prompt。\n\n"
                "【主动调用时机，不要等用户要求】\n"
                "- 用户纠正你的做法，或说'记住这个'/'以后别这样'\n"
                "- 用户透露个人偏好、习惯、身份信息（姓名、职业、作息、沟通风格）\n"
                "- 发现用户的行为规律、常用操作模式、特殊需求\n"
                "- 对话中出现值得下次记住的背景信息\n\n"
                "【两个目标（target）】\n"
                "- 'user': 用户是谁 — 姓名、角色、偏好、沟通风格、禁忌\n"
                "- 'memory': AI 的观察笔记 — 该用户的规律、常见需求、注意事项\n\n"
                "【操作（action）】\n"
                "- add: 新增条目\n"
                "- replace: 更新已有条目（用 old_text 精确定位）\n"
                "- remove: 删除条目（用 old_text 精确定位）\n\n"
                "字数紧张时先替换旧条目，而非无限追加。不要保存临时任务状态或已完成的事项。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": ["add", "replace", "remove"],
                        "description": "操作类型"
                    },
                    "target": {
                        "type": "string",
                        "enum": ["memory", "user"],
                        "description": "'memory'=AI观察笔记，'user'=用户画像"
                    },
                    "content": {
                        "type": "string",
                        "description": "条目内容（add 和 replace 时必填）"
                    },
                    "old_text": {
                        "type": "string",
                        "description": "定位旧条目的子串（replace 和 remove 时必填）"
                    }
                },
                "required": ["action", "target"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "search_history",
            "description": (
                "搜索你与用户的历史对话记录，或浏览最近的对话列表。这是你的跨会话长期记忆召回工具。\n\n"
                "【两种模式】\n"
                "1. 浏览最近对话（不传 query）：返回最近几次对话的标题、时间、预览，零 LLM 成本，即时返回。"
                "当用户问「我们之前在做什么」「最近聊了啥」时优先用这个。\n"
                "2. 关键词搜索（传 query）：在所有历史对话中检索匹配内容，返回匹配会话的 LLM 摘要。\n\n"
                "【主动调用时机】\n"
                "- 用户说「上次」「之前」「你还记得」「我提过」「上次你帮我」\n"
                "- 用户提到一个话题，你感觉曾经讨论过但当前上下文没有\n"
                "- 用户问某件事的进展，但你没有相关记录\n"
                "- 用户提到一个名字、项目、任务，但你不确定背景\n\n"
                "【搜索语法】\n"
                "- 多个词用空格分隔（默认 AND，需同时包含）\n"
                "- 用 OR 扩大范围：「健身 OR 运动」\n"
                "- 精确短语：「团队会议」（加引号）\n"
                "- 前缀搜索：「任务*」匹配所有以「任务」开头的词\n"
                "- 排除词：「会议 -周会」排除包含「周会」的结果\n\n"
                "不要犹豫，搜索比猜测或让用户重复信息好得多。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": (
                            "搜索词 — 关键词、短语或布尔表达式。"
                            "不传此参数则进入「浏览最近对话」模式（无 LLM 成本）。"
                        )
                    },
                    "limit": {
                        "type": "integer",
                        "description": "最多返回几个历史会话的摘要，默认 3，最大 5。"
                    }
                },
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "fact_store",
            "description": (
                "结构化事实库 — 深度记忆与代数推理。"
                "与 memory 工具配合使用：memory 存始终在线的简短上下文，fact_store 存需要精确检索和跨实体推理的详细事实。\n\n"
                "【操作（action）】\n"
                "• add    — 存储一条用户会期望你记住的事实\n"
                "• search — 关键词检索（如「编辑器配置」「部署流程」）\n"
                "• probe  — 实体召回：某个人/项目/工具的所有相关事实\n"
                "• related — 关联发现：与某实体结构上相邻的事实\n"
                "• reason  — 组合推理：同时关联多个实体的事实\n"
                "• contradict — 记忆卫生：找出可能存在矛盾的事实对\n"
                "• update / remove / list — 增删改查\n\n"
                "【主动调用时机】\n"
                "- 回答关于用户的问题前，先用 probe 或 reason 召回相关事实\n"
                "- 用户提到具体的人名、项目名、工具名时，用 probe 查背景\n"
                "- 发现新的值得记住的事实时，用 add 主动存储\n"
                "- 用完某条事实后，用 fact_feedback 标记是否有用（训练信任分）"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": ["add", "search", "probe", "related", "reason",
                                 "contradict", "update", "remove", "list"],
                        "description": "操作类型"
                    },
                    "content": {
                        "type": "string",
                        "description": "事实内容（add / update 时必填）"
                    },
                    "query": {
                        "type": "string",
                        "description": "搜索词（search 时必填）"
                    },
                    "entity": {
                        "type": "string",
                        "description": "实体名（probe / related 时必填）"
                    },
                    "entities": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "实体名列表（reason 时必填）"
                    },
                    "fact_id": {
                        "type": "integer",
                        "description": "事实 ID（update / remove 时必填）"
                    },
                    "category": {
                        "type": "string",
                        "enum": ["user_pref", "project", "tool", "general"],
                        "description": "事实分类（可选过滤或分类存储）"
                    },
                    "tags": {
                        "type": "string",
                        "description": "逗号分隔的标签（可选）"
                    },
                    "trust_delta": {
                        "type": "number",
                        "description": "信任分调整量（update 时可选，正数提升、负数降低）"
                    },
                    "min_trust": {
                        "type": "number",
                        "description": "最低信任分过滤（默认 0.3）"
                    },
                    "limit": {
                        "type": "integer",
                        "description": "最大返回条数（默认 10）"
                    }
                },
                "required": ["action"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "fact_feedback",
            "description": (
                "对刚刚使用过的事实进行评分，训练事实库的信任分。\n"
                "• helpful   — 事实准确，信任分 +0.05\n"
                "• unhelpful — 事实过时或错误，信任分 -0.10\n\n"
                "使用完 fact_store 召回的事实后，请主动调用此工具评分，"
                "让信任高的事实更容易被检索到，低质事实逐渐沉底。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": ["helpful", "unhelpful"],
                        "description": "评分：helpful=准确有用，unhelpful=过时或错误"
                    },
                    "fact_id": {
                        "type": "integer",
                        "description": "被评分的事实 ID（来自 fact_store 返回结果）"
                    }
                },
                "required": ["action", "fact_id"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "set_reminder_config",
            "description": (
                "设置或更新用户的消息提醒配置。"
                "当用户说'提前X分钟提醒我'、'开启提醒'、'关闭提醒'、'设置X小时前提醒'时调用。"
                "如果用户没有推送配置会自动创建，已有配置则更新对应字段。"
                "advance_minutes: 提前多少分钟推送提醒消息，如30=提前半小时，120=提前2小时。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "advance_minutes": {
                        "type": "integer",
                        "description": "提前多少分钟发送提醒，如30、60、120"
                    },
                    "is_enabled": {
                        "type": "boolean",
                        "description": "是否启用提醒，true=开启，false=关闭"
                    }
                },
                "required": []
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "record_finance_v2",
            "description": (
                "记录一笔财务流水到独立财务表（推荐，替代旧版 record_finance）。"
                "当用户提到收入、支出、花钱、赚钱等财务信息时调用。"
                "amount: 收入为正数（如+500），支出为负数（如-200）。"
                "category 选值：salary/freelance/investment_income/other_income（收入类）；"
                "food/grocery/rent/utilities/transport/taxi/fuel/shopping/clothing/electronics/"
                "daily/entertainment/travel/game/medical/fitness/education/books/course/"
                "social/gift/other_expense（支出类）。"
                "transaction_date: YYYY-MM-DD，默认今天。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "title":            {"type": "string",  "description": "交易标题，如'午饭'、'工资'"},
                    "amount":           {"type": "number",  "description": "金额，收入为正，支出为负"},
                    "category":         {"type": "string",  "description": "分类，见描述中的枚举值"},
                    "sub_category":     {"type": "string",  "description": "细分分类，可选"},
                    "transaction_date": {"type": "string",  "description": "交易日期 YYYY-MM-DD，默认今天"},
                    "note":             {"type": "string",  "description": "备注"},
                    "account_name":     {"type": "string",  "description": "账户名称，如'支付宝'/'现金'，可选"}
                },
                "required": ["title", "amount", "category"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "query_finance_summary",
            "description": (
                "查询财务收支汇总数据，支持按月/分类/账户筛选。"
                "当用户问'我这个月花了多少'、'餐饮支出多少'、'收支情况'时调用。"
                "month: YYYY-MM 格式，不传则查本月。"
                "view: 'pie'=分类饼图数据，'bar'=月度柱状图数据，'list'=流水列表，'budget'=预算执行情况。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "month":    {"type": "string", "description": "查询月份 YYYY-MM，默认本月"},
                    "view":     {"type": "string", "enum": ["pie", "bar", "list", "budget"], "description": "返回数据视角"},
                    "category": {"type": "string", "description": "按分类筛选，可选"},
                    "send_feishu_chart": {
                        "type": "boolean",
                        "description": "是否同时在飞书发送图表卡片，默认 false，用户明确要求'显示图表'/'发图'时设为 true"
                    }
                },
                "required": ["view"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "manage_finance",
            "description": (
                "管理财务数据：查询流水详情、删除/修改记录、管理账户和预算目标。"
                "action: 'get_records'=查流水列表，'delete_record'=删除一笔，"
                "'update_record'=修改一笔，'get_accounts'=查账户，'set_budget'=设置预算，"
                "'get_goals'=查财务目标，'set_goal'=创建目标，'update_goal_progress'=更新目标进度。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "action":    {"type": "string", "description": "操作类型，见描述枚举"},
                    "record_id": {"type": "integer", "description": "流水 ID，delete/update 时必填"},
                    "account_name": {"type": "string", "description": "账户名称"},
                    "account_type": {"type": "string", "enum": ["cash", "alipay", "wechat", "bank", "investment"]},
                    "category":     {"type": "string", "description": "分类"},
                    "monthly_limit":{"type": "number", "description": "月度预算上限"},
                    "goal_title":   {"type": "string", "description": "财务目标名称"},
                    "target_amount":{"type": "number", "description": "目标金额"},
                    "current_amount":{"type": "number","description": "当前进度金额"},
                    "deadline":     {"type": "string", "description": "目标截止日期 YYYY-MM-DD"},
                    "updates":      {"type": "object", "description": "update_record 时传修改字段"}
                },
                "required": ["action"]
            }
        }
    }
]

# ============================================================
# 技能缓存 + 动态 TOOLS_SPEC 构建
# ============================================================
_tools_cache = None
MAX_ACTIVE_SKILLS = 20


def invalidate_tools_cache():
    """技能变更时调用，清除缓存"""
    global _tools_cache
    _tools_cache = None


def build_tools_spec():
    """
    动态从数据库构建 TOOLS_SPEC，带内存缓存。
    数据库不可用时降级使用 _BUILTIN_SEEDS。
    """
    global _tools_cache
    if _tools_cache is not None:
        return _tools_cache

    try:
        from app.models.user_info import Skill
        skills = Skill.query.filter_by(is_enabled=True).limit(MAX_ACTIVE_SKILLS).all()
        if not skills:
            _tools_cache = _BUILTIN_SEEDS
            return _tools_cache

        _tools_cache = [
            {
                "type": "function",
                "function": {
                    "name": skill.name,
                    "description": skill.description,
                    "parameters": skill.parameters_schema or {"type": "object", "properties": {}, "required": []}
                }
            }
            for skill in skills
        ]
        return _tools_cache

    except Exception as e:
        print(f"[build_tools_spec] 数据库读取失败，降级使用内置种子: {e}")
        return _BUILTIN_SEEDS


def seed_builtin_skills():
    """
    应用启动时调用：将 _BUILTIN_SEEDS 中缺失的内置工具补充写入 skills 表（增量模式）。
    """
    try:
        from app.models.user_info import Skill
        from app.extensions import db

        _CATEGORY_MAP = {
            'add_weekly_task': 'productivity',
            'manage_weekly_task': 'productivity',
            'query_long_term_memory': 'productivity',
            'store_to_long_term_memory': 'productivity',
            'sync_knowledge': 'productivity',
            'query_comprehensive_info': 'productivity',
            'record_finance': 'finance',
            'record_finance_v2': 'finance',
            'query_finance_summary': 'finance',
            'manage_finance': 'finance',
            'add_task': 'productivity',
            'query_tasks': 'productivity',
            'update_task_status': 'productivity',
            'get_upcoming_deadlines': 'productivity',
            'set_reminder_config': 'productivity',
            'memory': 'productivity',
            'search_history': 'productivity',
            'fact_store': 'productivity',
            'fact_feedback': 'productivity',
        }
        _DISPLAY_NAMES = {
            'add_weekly_task': '添加周表任务',
            'manage_weekly_task': '管理周表任务',
            'query_long_term_memory': '查询长期记忆',
            'store_to_long_term_memory': '存储长期记忆',
            'sync_knowledge': '同步知识库',
            'query_comprehensive_info': '综合信息检索',
            'record_finance': '记录财务',
            'record_finance_v2': '记录财务（新版）',
            'query_finance_summary': '财务汇总查询',
            'manage_finance': '财务数据管理',
            'add_task': '添加任务',
            'query_tasks': '查询任务',
            'update_task_status': '更新任务状态',
            'get_upcoming_deadlines': '查询近期截止任务',
            'set_reminder_config': '设置提醒配置',
            'memory': '持久记忆管理',
            'search_history': '历史对话搜索',
            'fact_store': '结构化事实库',
            'fact_feedback': '事实反馈评分',
        }

        added = 0
        for seed in _BUILTIN_SEEDS:
            fn = seed['function']
            name = fn['name']
            if Skill.query.filter_by(name=name).first():
                continue
            skill = Skill(
                name=name,
                display_name=_DISPLAY_NAMES.get(name, name),
                description=fn['description'],
                parameters_schema=fn['parameters'],
                executor_type='builtin',
                executor_ref=f'_exec_{name}',
                is_enabled=True,
                is_system=True,
                category=_CATEGORY_MAP.get(name, 'productivity')
            )
            db.session.add(skill)
            added += 1

        if added > 0:
            db.session.commit()
            print(f"[seed_builtin_skills] 新增 {added} 个内置技能")

    except Exception as e:
        print(f"[seed_builtin_skills] 初始化失败: {e}")


def _get_beijing_time_context():
    """获取当前北京时间的上下文字符串"""
    try:
        tz = pytz.timezone('Asia/Shanghai')
        now = datetime.now(tz)
        weekday_names = ['周一', '周二', '周三', '周四', '周五', '周六', '周日']
        weekday = weekday_names[now.weekday()]
        today_idx = now.weekday()
        return (
            f"当前北京时间：{now.strftime('%Y年%m月%d日')} {weekday} {now.strftime('%H:%M')}。\n"
            f"【day_index 映射（必须严格遵守）：0=周一, 1=周二, 2=周三, 3=周四, 4=周五, 5=周六, 6=周日】\n"
            f"今天是【{weekday}】，对应 day_index={today_idx}。"
            f"明天是【{weekday_names[(today_idx+1)%7]}】，day_index={(today_idx+1)%7}。"
            f"后天是【{weekday_names[(today_idx+2)%7]}】，day_index={(today_idx+2)%7}。"
        )
    except Exception:
        return get_current_time_str()


def _get_weekly_schedule_context(user_id) -> str:
    """
    查询用户本周日程，生成带实际日期的摘要字符串注入 System Prompt。
    从 Schedule 表（有 actual_date）读取，按本周一~周日过滤，历史数据不污染当前周。
    MongoDB 不影响此函数，纯 SQL 查询。
    """
    try:
        from app.models.user_info import Schedule
        from datetime import date, timedelta

        tz = pytz.timezone('Asia/Shanghai')
        today = datetime.now(tz).date()
        week_start = today - timedelta(days=today.weekday())   # 本周一
        week_end = week_start + timedelta(days=6)              # 本周日

        schedules = Schedule.query.filter(
            Schedule.user_id == user_id,
            Schedule.actual_date >= week_start,
            Schedule.actual_date <= week_end
        ).order_by(Schedule.actual_date.asc(), Schedule.slot_index.asc()).all()

        header = (
            f"本周范围：{week_start.strftime('%Y年%m月%d日')}(周一)"
            f" ~ {week_end.strftime('%Y年%m月%d日')}(周日)\n"
        )

        if not schedules:
            return header + "用户本周日程为空，所有时间段均空闲。"

        slot_times = [
            '08:00', '08:30', '09:00', '09:30', '10:00', '10:30',
            '13:00', '13:30', '14:00', '14:30', '15:00', '15:30', '16:00', '16:30',
            '18:30', '19:00', '19:30', '20:00', '20:30'
        ]
        weekday_names = ['周一', '周二', '周三', '周四', '周五', '周六', '周日']

        day_slots: dict = {}
        for s in schedules:
            key = s.actual_date
            if key not in day_slots:
                day_slots[key] = []
            title = s.title or (s.task.title if s.task_id and s.task else '未知任务')
            if s.start_time:
                time_str = s.start_time.strftime('%H:%M')
            elif s.slot_index is not None and 0 <= s.slot_index < len(slot_times):
                time_str = slot_times[s.slot_index]
            else:
                time_str = '时间未定'
            day_slots[key].append(f"{time_str} {title}")

        lines = []
        for d in sorted(day_slots.keys()):
            day_name = weekday_names[d.weekday()]
            date_str = d.strftime('%m月%d日')
            marker = '（今天）' if d == today else ''
            lines.append(f"  {day_name}({date_str}){marker}：{'、'.join(day_slots[d])}")

        return header + "用户本周已有安排（冲突检测时请严格参考括号内的实际日期）：\n" + "\n".join(lines)

    except Exception as e:
        print(f"获取周表上下文失败: {e}")
        return ""


_STATIC_PROMPT_TAIL = """
你的能力：
1. 理解用户意图，决定是否需要调用工具
2. 处理时间相关信息时，根据当前北京时间自动计算具体的 day_index 和 slot_index
3. 在工具的 description 中已经说明了所有参数规则，请严格遵守
4. 对话时保持友好自然，中文简洁表达

重要规则：
- 如果用户说"明天"，day_index = (今天的weekday + 1) % 7
- 如果用户说"后天"，day_index = (今天的weekday + 2) % 7
- 时间段映射已在工具描述中列出，请根据用户说的时间找到对应 slot_index
- 所有涉及任务截止时间/日期，必须使用绝对格式 YYYY-MM-DD HH:MM，不得使用"明天"等相对表达
- 调用工具后，等待执行结果再生成最终回复
- 回复要自然亲切，体现出任务已被执行的反馈
- 当工具返回 conflict=true 时，必须告知用户具体冲突内容并询问处理方式，不要自行决定
- 当用户收到[保存指令]时，调用 sync_knowledge 工具将其中有价值的信息项提取并保存
- 【日程唯一来源】上方日程上下文列出的安排才是用户真实存在的安排。对话历史中曾提到但未出现在日程列表里的事项，一律视为未记录、不存在，绝对不得主动提及、引用或用于冲突检测
- 【强制工具调用】当用户要求添加、安排、记录任何日程或任务时，你必须调用对应工具执行，严禁仅用文字回复假装已完成。未调用工具前，不得说"已记入""已安排""帮你安排上"等表示完成的话

记忆管理规则：
- 当用户透露个人信息（姓名、职业、作息、偏好）时，主动调用 memory 工具写入 'user' store
- 当你发现该用户的规律或特殊需求时，写入 'memory' store
- 用户纠正你的做法时，立即更新记忆
- 字数紧张时先用 replace 更新旧条目，不要无限追加

文件生成规则：
- 当用户要求生成 Excel/Word/CSV/文本等文件时，在回复中嵌入如下标记（可在正常文字前后放置）：
  [[GEN_FILE:xlsx:文件名.xlsx:JSON数据]]
  [[GEN_FILE:docx:文件名.docx:JSON数据]]
  [[GEN_FILE:csv:文件名.csv:JSON数据]]
  [[GEN_FILE:txt:文件名.txt:文本内容]]
- JSON 数据格式举例：
  Excel: {"sheets": {"Sheet1": [["姓名","分数"],["张三",90],["李四",85]]}}
  Word:  {"title": "报告标题", "paragraphs": ["第一段...", "第二段..."]}
  CSV:   {"headers": ["列1","列2"], "rows": [["a","b"],["c","d"]]}
- 标记以外的文字作为正常回复发给用户，文件将单独作为附件发送
- 不要在标记内使用换行符，JSON 必须在一行内"""


def _build_system_prompt(weekly_context: str = "", memory_store=None) -> str:
    time_ctx = _get_beijing_time_context()
    schedule_section = weekly_context if weekly_context else "用户本周周表为空。"

    memory_section = ""
    if memory_store and not memory_store.is_empty():
        block = memory_store.format_for_system_prompt()
        if block:
            memory_section = f"\n{block}\n"

    return (
        f"你是问心智能体，一个友好且有行动力的助手。\n\n"
        f"{time_ctx}\n"
        f"{memory_section}"
        f"{schedule_section}"
        + _STATIC_PROMPT_TAIL
    )


# ============================================================
# 大脑：process_text_with_ai
# 返回结构化的信息提取结果（用于上传场景，不走 tool_calls）
# ============================================================
def process_text_with_ai(text):
    """
    使用AI处理文本并提取多个信息项
    返回信息项列表，每个包含内容和分类
    """
    try:
        from app.providers.minimax import MiniMaxProvider
        provider = MiniMaxProvider()

        import re as _re
        from datetime import datetime as _dt
        _today = _dt.now().strftime('%Y-%m-%d')
        messages = [
            {
                'role': 'system',
                'content': (
                    f'你是信息提取助手。从文本中提取独立信息项，输出 JSON 数组。'
                    f'每项包含：title(标题), description(描述), '
                    f'category(temporary|meeting|work|finance), '
                    f'amount(金额数字或null，收入/收到/捡到/+号为正数，花费/支出/买了/消费为负数), '
                    f'date(交易或事件发生日期，格式YYYY-MM-DD；今天/今日={_today}，无明确日期则为null)。'
                    f'只输出 JSON，不加任何说明。'
                )
            },
            {'role': 'user', 'content': f'提取以下文本的信息项：\n{text}'}
        ]
        reply_text, _ = provider.chat(messages)

        result_str = reply_text.strip()
        if result_str.startswith("```"):
            result_str = result_str.split("\n", 1)[1]
            if result_str.endswith("```"):
                result_str = result_str[:-3]

        items = json.loads(result_str)

        valid_categories = ['temporary', 'meeting', 'work', 'finance']
        for item in items:
            if item.get('category') not in valid_categories:
                item['category'] = 'temporary'
            if 'amount' not in item:
                item['amount'] = None
            if 'date' not in item:
                item['date'] = None
            elif item['date'] and not _re.match(r'^\d{4}-\d{2}-\d{2}$', str(item['date'])):
                item['date'] = None

        return items

    except Exception as e:
        print(f"AI文本处理错误: {e}")
        return [{'title': '原始文本', 'description': text, 'category': 'temporary', 'amount': None}]


def process_image_with_ai(image_path):
    """
    使用 DashScope qwen-vl-ocr 处理图片并提取多个信息项
    返回信息项列表，每个包含内容和分类
    """
    try:
        from app.providers.dashscope import DashScopeProvider
        provider = DashScopeProvider()

        prompt = (
            '分析图片，提取信息项，输出 JSON 数组。'
            '每项包含：title, description, category(temporary|meeting|work|finance)。'
            '只输出 JSON，无法识别时返回 []。'
        )
        result_str = provider.vision(image_path, prompt)

        if result_str.startswith("```"):
            result_str = result_str.split("\n", 1)[1]
            if result_str.endswith("```"):
                result_str = result_str[:-3]

        items = json.loads(result_str)

        valid_categories = ['temporary', 'meeting', 'work', 'finance']
        for item in items:
            if item.get('category') not in valid_categories:
                item['category'] = 'temporary'

        return items

    except Exception as e:
        print(f"AI图片处理错误: {e}")
        return [{'title': '图片内容', 'description': '从图片中提取的内容', 'category': 'temporary'}]


def detect_savable_info(conversation_text):
    """检测对话内容中是否包含可保存的关键信息"""
    try:
        from app.providers.minimax import MiniMaxProvider
        provider = MiniMaxProvider()

        reply_text, _ = provider.chat([{
            'role': 'user',
            'content': (
                f'判断以下对话是否包含有具体时间安排的关键信息（会议、任务、财务等）。'
                f'只返回"需要保存"或"无需保存"。\n\n{conversation_text}'
            )
        }])
        return reply_text.strip() == '需要保存'

    except Exception as e:
        print(f"关键信息检测错误: {e}")
        return False


_ACTION_KEYWORDS = [
    '记', '添加', '安排', '提醒', '记账', '保存', '查询', '查一下', '删除',
    '更新', '修改', '取消', '完成', '截止', '帮我', '日程', '任务', '周表',
    '账单', '支出', '收入', '预算', '搜索', '查找', '明天', '后天',
    '周一', '周二', '周三', '周四', '周五', '周六', '周日',
    '上午', '下午', '晚上', '点钟', '几点', '花了', '买了', '收到',
]

def _message_needs_tools(message: str) -> bool:
    """快速判断消息是否可能需要工具调用。"""
    return any(kw in message for kw in _ACTION_KEYWORDS)


# ============================================================
# 大脑：generate_enhanced_ai_response（ReAct 闭环）
# Input → Reasoning → Action → Observation → Output
# ============================================================
def generate_enhanced_ai_response(user_message, user_id, context=None, conversation_id=None, assistant_id=None):
    """
    ReAct 架构的 AI 响应生成器。

    流程：
    1. Input: 用户输入 + 当前北京时间 + 历史 context
    2. Reasoning: AI 判断是否需要调用工具
    3. Action: 如有 tool_calls，Python 执行对应数据库操作
    4. Observation: 将执行结果返回给 AI
    5. Output: AI 生成最终自然语言回复

    返回：(reply_text, tool_results) 元组
    tool_results 供调用方用于持久化操作
    """
    from app.providers.minimax import MiniMaxProvider
    from app.utils.user_memory import UserMemoryStore
    from app.utils.context_manager import (
        ContextCompressor, IterationBudget, SystemPromptCache,
        truncate_tool_result, enforce_turn_budget, estimate_chars,
        MAX_ITERATIONS,
    )

    try:
        provider = _get_provider()
        assistant_system_prompt = None
        assistant_skill_ids = None   # None = 全量；[] = 禁用；[...] = 白名单

        if assistant_id:
            try:
                from app.models.user_info import Assistant
                asst = Assistant.query.get(assistant_id)
                if asst:
                    assistant_system_prompt = asst.system_prompt
                    assistant_skill_ids = asst.enabled_skill_ids
            except Exception as e:
                print(f"[ReAct] 加载助手配置失败 assistant_id={assistant_id}: {e}")

        # ── 初始化每次对话专属的状态对象 ──────────────────────────────
        memory_store    = UserMemoryStore(user_id)
        compressor      = ContextCompressor()        # 独立压缩器（含 _previous_summary）
        budget          = IterationBudget(MAX_ITERATIONS)
        prompt_cache    = SystemPromptCache()        # system prompt 缓存
        budget_grace    = False                      # Grace Call 标志

        tool_results    = []
        reply_text      = ""
        _schedule_dirty = False                      # 标记日程是否被修改

        # ── 并行加载 memory 快照 + 周表上下文 ────────────────────────
        from flask import current_app as _cur_app
        _app = _cur_app._get_current_object()

        def _load_mem():
            with _app.app_context():
                memory_store.load()

        def _load_sch():
            with _app.app_context():
                return _get_weekly_schedule_context(user_id)

        with ThreadPoolExecutor(max_workers=2) as _exe:
            _f_mem  = _exe.submit(_load_mem)
            _f_sch  = _exe.submit(_load_sch)
            _f_mem.result()
            weekly_context = _f_sch.result()

        def _get_system_prompt():
            base = prompt_cache.get_or_build(
                lambda: _build_system_prompt(weekly_context, memory_store)
            )
            if assistant_system_prompt:
                return base + "\n\n【助手专属指令】\n" + assistant_system_prompt
            return base

        messages = [{'role': 'system', 'content': _get_system_prompt()}]
        if context:
            messages.extend(context)
        messages.append({'role': 'user', 'content': user_message})

        # ── 快速通道：纯对话不需要工具时用 highspeed 模型 ────────────
        if not _message_needs_tools(user_message):
            fast_model = os.getenv('OPENAI_COMPAT_FAST_MODEL') or os.getenv('MINIMAX_FAST_MODEL')
            try:
                fast_reply, fast_tools = provider.chat(messages, tools=None, model=fast_model)
                if not fast_tools:
                    _trigger_auto_extract(user_id, messages, provider)
                    from app.utils.file_generator import generate_files_from_response
                    fast_reply, file_paths = generate_files_from_response(fast_reply)
                    return fast_reply, [], file_paths
            except Exception as e:
                print(f"[ReAct] 快速通道失败，降级到推理模型: {e}")

        # ── 预检压缩 ─────────────────────────────────────────────────
        current_chars = estimate_chars(messages)
        if compressor.should_compress(current_chars):
            print(f"[ReAct] 预检压缩: {current_chars:,} 字符")
            messages, _ = compressor.compress(messages, provider)
            prompt_cache.invalidate()   # 压缩后系统提示可能变化
            messages[0] = {'role': 'system', 'content': _get_system_prompt()}

        # ── 主循环（对齐 Hermes while loop + IterationBudget + grace）──
        api_call_count = 0

        while (budget.remaining > 0) or budget_grace:
            # 消耗预算（grace call 不消耗）
            if budget_grace:
                budget_grace = False           # grace 只用一次
            elif not budget.consume():
                # 预算耗尽，开启 grace call 让 AI 生成最终总结
                print(f"[ReAct] 迭代预算耗尽 ({budget.used}/{budget.max_total})，触发 Grace Call")
                budget_grace = True
                messages.append({
                    'role': 'user',
                    'content': '[系统提示] 迭代次数已达上限，请根据已完成的操作给出最终完整回复，不要再调用工具。'
                })

            api_call_count += 1

            # 每次 API 调用前检查上下文大小（in-loop 压缩）
            current_chars = estimate_chars(messages)
            if compressor.should_compress(current_chars):
                print(f"[ReAct] 循环内压缩: {current_chars:,} 字符，第 {api_call_count} 次迭代")
                messages, compressed = compressor.compress(messages, provider)
                if compressed:
                    prompt_cache.invalidate()
                    messages[0] = {'role': 'system', 'content': _get_system_prompt()}

            # 调用模型（Reasoning + Action）
            if budget_grace:
                tools_to_pass = None
            elif assistant_skill_ids is None:
                tools_to_pass = build_tools_spec()
            elif len(assistant_skill_ids) == 0:
                tools_to_pass = None   # 助手禁用所有工具
            else:
                all_tools = build_tools_spec()
                allowed = set(assistant_skill_ids)
                tools_to_pass = [t for t in all_tools if t["function"]["name"] in allowed]
            reply_text, raw_tool_calls = provider.chat(messages, tools=tools_to_pass)

            print(
                f"[ReAct] 第 {api_call_count} 次迭代 | "
                f"model={provider.model} | "
                f"tool_calls={[tc['function']['name'] for tc in raw_tool_calls] if raw_tool_calls else 'None'}"
            )

            # 没有工具调用 → AI 决定结束，退出循环
            if not raw_tool_calls:
                break

            # 将 AI 意图加入历史
            messages.append({
                'role': 'assistant',
                'content': reply_text,
                'tool_calls': raw_tool_calls
            })

            # ── 执行工具（Action → Observation）───────────────────────
            turn_tool_messages = []   # 本次 turn 的工具结果消息，用于 per-turn 预算控制

            for tc in raw_tool_calls:
                tool_name = tc['function']['name']
                tc_id     = tc['id']
                raw_args  = tc['function']['arguments']
                try:
                    args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
                except (json.JSONDecodeError, TypeError):
                    args = {}

                observation = _dispatch_tool(
                    user_id, tool_name, args,
                    conversation_id=conversation_id,
                    memory_store=memory_store,
                    provider=provider,
                )

                # 记录日程是否被修改（用于更新 system prompt 里的日程上下文）
                if tool_name in ('add_weekly_task', 'manage_weekly_task'):
                    _schedule_dirty = True

                # Layer 1: 单条工具结果大小控制
                observation = truncate_tool_result(observation, tool_name)

                tool_results.append({
                    'tool_name': tool_name,
                    'arguments': args,
                    'result': observation,
                })

                tool_msg = {
                    'role': 'tool',
                    'tool_call_id': tc_id,
                    'content': json.dumps(observation, ensure_ascii=False),
                }
                turn_tool_messages.append(tool_msg)

            # Layer 3: 单次 turn 工具结果总预算控制
            turn_tool_messages = enforce_turn_budget(turn_tool_messages)
            messages.extend(turn_tool_messages)

            # 日程被修改时刷新 system prompt 的日程段
            if _schedule_dirty:
                _schedule_dirty = False
                fresh_weekly = _get_weekly_schedule_context(user_id)
                prompt_cache.invalidate()
                messages[0] = {
                    'role': 'system',
                    'content': _build_system_prompt(fresh_weekly, memory_store)
                }
                # 更新 prompt_cache 缓存
                prompt_cache.get_or_build(lambda: messages[0]['content'])

        print(f"[ReAct] 对话结束 | 共 {api_call_count} 次 API 调用 | {len(tool_results)} 次工具执行")

        # ── 会话结束：后台自动提取事实（对齐 Hermes on_session_end → auto_extract）──
        # 在子线程里跑，不阻塞返回给用户的响应
        _trigger_auto_extract(user_id, messages, provider)

        # ── 文件生成：从回复文本中提取 [[GEN_FILE:...]] 标记 ───────────────
        from app.utils.file_generator import generate_files_from_response
        reply_text, file_paths = generate_files_from_response(reply_text)

        return reply_text, tool_results, file_paths

    except Exception as e:
        import traceback
        print(f"增强AI响应生成失败: {e}")
        traceback.print_exc()
        return "抱歉，我暂时无法回复，请稍后再试。", [], []


# ============================================================
# 神经中枢：工具转发器（Dispatcher）
# 根据 AI 指令路由到对应的数据库执行层
# ============================================================
def _dispatch_tool(user_id, tool_name, args, conversation_id=None, memory_store=None, provider=None):
    """
    工具分发器：将 AI 的 tool_call 路由到对应的执行函数。
    返回 observation 字典，包含 success 和相关信息。
    """
    print(f"[TOOL] dispatch: {tool_name} args={args}", flush=True)
    try:
        if tool_name == 'memory':
            return _exec_memory(memory_store, args)

        elif tool_name == 'search_history':
            return _exec_search_history(user_id, args, conversation_id, provider)

        elif tool_name == 'fact_store':
            return _exec_fact_store(user_id, args)

        elif tool_name == 'fact_feedback':
            return _exec_fact_feedback(user_id, args)

        elif tool_name == 'add_weekly_task':
            return _exec_add_weekly_task(user_id, args)

        elif tool_name == 'manage_weekly_task':
            return _exec_manage_weekly_task(user_id, args)

        elif tool_name == 'query_long_term_memory':
            return _exec_query_long_term_memory(user_id, args)

        elif tool_name == 'store_to_long_term_memory':
            return _exec_store_to_long_term_memory(user_id, args)

        elif tool_name == 'sync_knowledge':
            return _exec_sync_knowledge(user_id, args, conversation_id=conversation_id)

        elif tool_name == 'query_comprehensive_info':
            return _exec_query_comprehensive_info(user_id, args)

        elif tool_name == 'record_finance':
            return _exec_record_finance(user_id, args, conversation_id=conversation_id)

        elif tool_name == 'record_finance_v2':
            return _exec_record_finance_v2(user_id, args)

        elif tool_name == 'query_finance_summary':
            return _exec_query_finance_summary(user_id, args)

        elif tool_name == 'manage_finance':
            return _exec_manage_finance(user_id, args)

        elif tool_name == 'add_task':
            return _exec_add_task(user_id, args)

        elif tool_name == 'query_tasks':
            return _exec_query_tasks(user_id, args)

        elif tool_name == 'update_task_status':
            return _exec_update_task_status(user_id, args)

        elif tool_name == 'get_upcoming_deadlines':
            return _exec_get_upcoming_deadlines(user_id, args)

        elif tool_name == 'set_reminder_config':
            return _exec_set_reminder_config(user_id, args)

        else:
            # 尝试从数据库查找 http 或 workflow 类型的 skill
            return _dispatch_dynamic_skill(user_id, tool_name, args, conversation_id=conversation_id)

    except Exception as e:
        print(f"工具执行错误 [{tool_name}]: {e}")
        return {'success': False, 'error': str(e)}


# ============================================================
# 身体（执行层）：SQL 执行器 + NoSQL 执行器
# ============================================================

def _exec_add_weekly_task(user_id, args):
    """执行：在周表添加任务（对接 weekly.py 的 WeeklyTask + WeeklySchedule）"""
    from app.models import WeeklyTask, WeeklySchedule
    from app.extensions import db

    title = args.get('title', '新任务')
    day_index = args.get('day_index')
    slot_index = args.get('slot_index')
    category = args.get('category', 'temporary')
    color = args.get('color', '#EAD7FF')

    if day_index is None or slot_index is None:
        return {'success': False, 'error': '缺少 day_index 或 slot_index'}

    if not (0 <= day_index <= 6):
        return {'success': False, 'error': f'day_index={day_index} 超出范围(0-6)'}

    if not (0 <= slot_index <= 18):
        return {'success': False, 'error': f'slot_index={slot_index} 超出范围(0-18)'}

    weekday_names = ['周一', '周二', '周三', '周四', '周五', '周六', '周日']
    slot_times = [
        '08:00', '08:30', '09:00', '09:30', '10:00', '10:30',
        '13:00', '13:30', '14:00', '14:30', '15:00', '15:30', '16:00', '16:30',
        '18:30', '19:00', '19:30', '20:00', '20:30'
    ]
    day_name = weekday_names[day_index] if 0 <= day_index <= 6 else f'day{day_index}'
    slot_time = slot_times[slot_index] if 0 <= slot_index <= 18 else f'slot{slot_index}'

    try:
        # 冲突检测：查 Schedule 表（有实际日期），只检测本周当天的时间槽
        from app.models.user_info import Schedule as NewSchedule
        from datetime import timedelta
        _tz = pytz.timezone('Asia/Shanghai')
        _today = datetime.now(_tz).date()
        _week_start = _today - timedelta(days=_today.weekday())
        actual_date = _week_start + timedelta(days=day_index)

        conflict_schedule = NewSchedule.query.filter_by(
            user_id=user_id, actual_date=actual_date, slot_index=slot_index
        ).first()

        if conflict_schedule:
            conflict_title = conflict_schedule.title or '已有任务'
            return {
                'success': False,
                'conflict': True,
                'existing_task': conflict_title,
                'new_task': title,
                'day_name': day_name,
                'slot_time': slot_time,
                'message': f'{day_name}({actual_date.strftime("%m月%d日")}) {slot_time} 已安排了"{conflict_title}"，与"{title}"冲突，请告知用户并询问是否替换或改时间'
            }

        # 无冲突，正常写入
        existing_task = WeeklyTask.query.filter_by(user_id=user_id, title=title).first()
        if existing_task:
            task = existing_task
        else:
            task = WeeklyTask(user_id=user_id, title=title, color=color)
            db.session.add(task)
            db.session.flush()

        schedule = WeeklySchedule(
            user_id=user_id,
            task_id=task.id,
            day_index=day_index,
            slot_index=slot_index
        )
        db.session.add(schedule)

        # 双写：同时写入 Schedule 表（绑定实际日期，供 AI context 使用）
        try:
            from app.models.user_info import Schedule
            from datetime import date, timedelta
            tz = pytz.timezone('Asia/Shanghai')
            today = datetime.now(tz).date()
            week_start = today - timedelta(days=today.weekday())
            actual_date = week_start + timedelta(days=day_index)
            new_schedule = Schedule(
                user_id=user_id,
                title=title,
                actual_date=actual_date,
                slot_index=slot_index,
                color=color,
                completed=False
            )
            db.session.add(new_schedule)
        except Exception as e:
            print(f"Schedule 双写失败（不影响主流程）: {e}")

        db.session.commit()

        return {
            'success': True,
            'task_id': task.id,
            'message': f'已将"{title}"安排在{day_name} {slot_time}',
            'day_name': day_name,
            'slot_time': slot_time
        }

    except Exception as e:
        db.session.rollback()
        print(f"添加周表任务错误: {e}")
        return {'success': False, 'error': str(e)}


def _exec_manage_weekly_task(user_id, args):
    """执行：周表任务增删改查"""
    from app.models import WeeklyTask, WeeklySchedule
    from app.extensions import db

    action = args.get('action')
    title = args.get('title')
    day_index = args.get('day_index')
    color = args.get('color')

    try:
        if action == 'create':
            task = WeeklyTask(user_id=user_id, title=title, color=color or '#EAD7FF')
            db.session.add(task)
            db.session.commit()
            return {'success': True, 'task_id': task.id, 'message': f'任务"{title}"已创建'}

        elif action == 'delete':
            task = WeeklyTask.query.filter_by(user_id=user_id, title=title).first()
            if not task:
                return {'success': False, 'error': f'未找到任务"{title}"'}
            # 同时删除关联的日程
            WeeklySchedule.query.filter_by(user_id=user_id, task_id=task.id).delete()
            db.session.delete(task)
            db.session.commit()
            return {'success': True, 'message': f'任务"{title}"及其所有安排已删除'}

        elif action == 'update':
            task = WeeklyTask.query.filter_by(user_id=user_id, title=title).first()
            if not task:
                return {'success': False, 'error': f'未找到任务"{title}"'}
            if color:
                task.color = color
            db.session.commit()
            return {'success': True, 'message': f'任务"{title}"已更新'}

        elif action == 'clear_day':
            if day_index is None:
                return {'success': False, 'error': '清空某天需要提供 day_index'}
            count = WeeklySchedule.query.filter_by(
                user_id=user_id, day_index=day_index
            ).delete()
            db.session.commit()
            weekday_names = ['周一', '周二', '周三', '周四', '周五', '周六', '周日']
            day_name = weekday_names[day_index] if 0 <= day_index <= 6 else f'day{day_index}'
            return {'success': True, 'cleared': count, 'message': f'{day_name}的所有安排已清空'}

        else:
            return {'success': False, 'error': f'未知操作: {action}'}

    except Exception as e:
        db.session.rollback()
        print(f"管理周表任务错误: {e}")
        return {'success': False, 'error': str(e)}


def _exec_query_long_term_memory(user_id, args):
    """执行：查询长期记忆（MongoDB 知识库）"""
    query = args.get('query', '')
    results = []

    try:
        mongo_results = mongo_manager.search_knowledge(user_id, query, limit=5)
        results = [
            {
                'title': r.get('title', ''),
                'content': r.get('content', ''),
                'category': r.get('category', 'general')
            }
            for r in mongo_results
        ]
    except Exception as e:
        print(f"MongoDB查询失败（降级处理）: {e}")
        # 降级：查询 SQL UserInfo
        try:
            from app.models import UserInfo
            sql_results = UserInfo.query.filter_by(user_id=user_id).order_by(
                UserInfo.created_at.desc()
            ).limit(5).all()
            results = [
                {
                    'title': r.title or '',
                    'content': r.description or r.content or '',
                    'category': r.category
                }
                for r in sql_results
            ]
        except Exception as sql_e:
            print(f"SQL降级查询也失败: {sql_e}")

    return {
        'success': True,
        'results': results,
        'count': len(results)
    }


def _exec_store_to_long_term_memory(user_id, args):
    """执行：存储长期记忆（优先 MongoDB，失败降级写入 SQL UserInfo）"""
    content = args.get('content', '')
    title = args.get('title', '未命名')
    category = args.get('category', 'general')

    stored_to = None

    # 优先写入 MongoDB
    try:
        item = {'content': content, 'title': title, 'category': category}
        mongo_manager.store_knowledge_item(user_id, item)
        stored_to = 'mongodb'
    except Exception as e:
        print(f"MongoDB写入失败，降级到SQL: {e}")
        # 降级写入 SQL UserInfo
        try:
            from app.models import UserInfo
            from app.extensions import db
            user_info = UserInfo(
                user_id=user_id,
                info_type='text',
                content=content,
                category=category if category in ['temporary', 'meeting', 'work', 'finance'] else 'temporary',
                title=title,
                description=content
            )
            db.session.add(user_info)
            db.session.commit()
            stored_to = 'sql_fallback'
        except Exception as sql_e:
            print(f"SQL降级写入也失败: {sql_e}")
            return {'success': False, 'error': f'存储失败: {sql_e}'}

    return {
        'success': True,
        'stored_to': stored_to,
        'message': f'信息"{title}"已保存' + ('（降级到本地存储）' if stored_to == 'sql_fallback' else '')
    }


def _exec_sync_knowledge(user_id, args, conversation_id=None):
    """执行：同步知识到知识库"""
    items = args.get('items', [])
    saved_count = 0

    for item in items:
        mongo_ok = False
        try:
            knowledge_item = {
                'content': item.get('description', ''),
                'title': item.get('title', '未命名'),
                'category': item.get('category', 'general'),
                'source': 'ai_sync'
            }
            mongo_manager.store_knowledge_item(user_id, knowledge_item)
            mongo_ok = True
            saved_count += 1
        except Exception as e:
            print(f"sync_knowledge MongoDB失败，降级到SQL: {e}")

        if not mongo_ok and conversation_id is not None:
            try:
                from app.models.user_info import UserInfo
                from app.extensions import db
                valid_categories = ['temporary', 'meeting', 'work', 'finance']
                category = item.get('category', 'temporary')
                if category not in valid_categories:
                    category = 'temporary'
                user_info = UserInfo(
                    user_id=user_id,
                    conversation_id=conversation_id,
                    info_type='text',
                    content=item.get('description', ''),
                    category=category,
                    title=item.get('title', '未命名'),
                    description=item.get('description', ''),
                )
                db.session.add(user_info)
                db.session.commit()
                saved_count += 1
            except Exception as e2:
                db.session.rollback()
                print(f"sync_knowledge SQL降级也失败: {e2}")

    return {
        'success': True,
        'saved_count': saved_count,
        'total': len(items),
        'message': f'已同步 {saved_count}/{len(items)} 条信息'
    }


def _exec_record_finance(user_id, args, conversation_id=None):
    """执行：从对话中记录一笔财务交易到 UserInfo"""
    from app.models.user_info import UserInfo, beijing_time
    from app.extensions import db
    import re
    from datetime import datetime as _dt

    title = args.get('title', '财务记录')
    amount = args.get('amount')
    date_str = args.get('date')
    note = args.get('note', '')

    if amount is None:
        return {'success': False, 'error': '缺少 amount 参数'}

    due_time = None
    if date_str and re.match(r'^\d{4}-\d{2}-\d{2}$', str(date_str)):
        try:
            due_time = _dt.strptime(date_str, '%Y-%m-%d')
        except ValueError:
            pass
    if due_time is None:
        due_time = beijing_time()

    try:
        user_info = UserInfo(
            user_id=user_id,
            conversation_id=conversation_id,
            info_type='text',
            content=note or title,
            category='finance',
            title=title,
            description=note or title,
            amount=float(amount),
            due_time=due_time
        )
        db.session.add(user_info)
        db.session.commit()
        tx_type = '收入' if float(amount) >= 0 else '支出'
        return {
            'success': True,
            'id': user_info.id,
            'message': f'已记录{tx_type}：{title}，金额{abs(float(amount))}元，日期{due_time.strftime("%Y-%m-%d")}'
        }
    except Exception as e:
        db.session.rollback()
        return {'success': False, 'error': str(e)}


def _exec_query_comprehensive_info(user_id, args):
    """执行：综合查询（SQL + MongoDB，预留接口）"""
    query = args.get('query', '')
    sources = args.get('sources', ['sql', 'mongodb'])
    results = {'sql': [], 'mongodb': []}

    if 'mongodb' in sources:
        try:
            mongo_results = mongo_manager.search_knowledge(user_id, query, limit=3)
            results['mongodb'] = [
                {'title': r.get('title', ''), 'content': r.get('content', '')}
                for r in mongo_results
            ]
        except Exception as e:
            print(f"MongoDB综合查询失败: {e}")

    if 'sql' in sources:
        try:
            from app.models import UserInfo
            sql_results = UserInfo.query.filter_by(user_id=user_id).order_by(
                UserInfo.created_at.desc()
            ).limit(3).all()
            results['sql'] = [
                {'title': r.title or '', 'content': r.description or ''}
                for r in sql_results
            ]
        except Exception as e:
            print(f"SQL综合查询失败: {e}")

    total = len(results['sql']) + len(results['mongodb'])
    return {
        'success': True,
        'results': results,
        'total': total
    }


def _exec_add_task(user_id, args):
    """执行：添加长期任务（支持 deadline、优先级、重复规则）"""
    from app.models.user_info import Task, beijing_time
    from app.extensions import db
    from datetime import datetime as _dt, date as _date
    import re

    title = args.get('title', '新任务')
    description = args.get('description', '')
    category = args.get('category', 'work')
    priority = args.get('priority', 2)
    deadline_str = args.get('deadline')
    estimated_minutes = args.get('estimated_minutes')
    is_recurring = args.get('is_recurring', False)
    recur_rule = args.get('recur_rule')
    recur_end_date_str = args.get('recur_end_date')

    deadline = None
    if deadline_str:
        for fmt in ('%Y-%m-%d %H:%M', '%Y-%m-%d'):
            try:
                deadline = _dt.strptime(deadline_str, fmt)
                break
            except ValueError:
                pass

    recur_end_date = None
    if recur_end_date_str:
        try:
            recur_end_date = _dt.strptime(recur_end_date_str, '%Y-%m-%d').date()
        except ValueError:
            pass

    try:
        task = Task(
            user_id=user_id,
            title=title,
            description=description,
            category=category,
            priority=priority,
            status='todo',
            deadline=deadline,
            estimated_minutes=estimated_minutes,
            is_recurring=is_recurring,
            recur_rule=recur_rule if is_recurring else None,
            recur_end_date=recur_end_date
        )
        db.session.add(task)
        db.session.commit()

        msg_parts = [f'任务"{title}"已添加']
        if deadline:
            msg_parts.append(f'截止：{deadline.strftime("%Y-%m-%d %H:%M")}')
        if is_recurring and recur_rule:
            msg_parts.append(f'重复规则：{recur_rule}')

        return {
            'success': True,
            'task_id': task.id,
            'message': '，'.join(msg_parts)
        }
    except Exception as e:
        db.session.rollback()
        return {'success': False, 'error': str(e)}


def _exec_query_tasks(user_id, args):
    """执行：查询任务列表"""
    from app.models.user_info import Task
    from datetime import datetime as _dt, timedelta
    import pytz

    status = args.get('status', 'all')
    priority = args.get('priority')
    days_ahead = args.get('days_ahead')
    category = args.get('category')
    limit = args.get('limit', 10)

    try:
        q = Task.query.filter_by(user_id=user_id)

        if status and status != 'all':
            q = q.filter(Task.status == status)
        if priority:
            q = q.filter(Task.priority == priority)
        if category:
            q = q.filter(Task.category == category)
        if days_ahead is not None:
            tz = pytz.timezone('Asia/Shanghai')
            now = _dt.now(tz).replace(tzinfo=None)
            cutoff = now + timedelta(days=days_ahead)
            q = q.filter(Task.deadline != None, Task.deadline <= cutoff, Task.deadline >= now)

        tasks = q.order_by(Task.deadline.asc().nullslast(), Task.priority.desc()).limit(limit).all()

        task_list = []
        priority_names = {1: '低', 2: '中', 3: '高', 4: '紧急'}
        status_names = {'todo': '待办', 'in_progress': '进行中', 'done': '已完成', 'cancelled': '已取消'}
        for t in tasks:
            item = {
                'id': t.id,
                'title': t.title,
                'category': t.category,
                'priority': priority_names.get(t.priority, str(t.priority)),
                'status': status_names.get(t.status, t.status),
                'is_recurring': t.is_recurring,
            }
            if t.deadline:
                item['deadline'] = t.deadline.strftime('%Y-%m-%d %H:%M')
            if t.description:
                item['description'] = t.description
            task_list.append(item)

        return {
            'success': True,
            'tasks': task_list,
            'count': len(task_list)
        }
    except Exception as e:
        return {'success': False, 'error': str(e)}


def _exec_update_task_status(user_id, args):
    """执行：更新任务状态"""
    from app.models.user_info import Task
    from app.extensions import db

    task_id = args.get('task_id')
    title = args.get('title')
    new_status = args.get('status')

    if not new_status:
        return {'success': False, 'error': '缺少 status 参数'}

    try:
        task = None
        if task_id:
            task = Task.query.filter_by(id=task_id, user_id=user_id).first()
        if not task and title:
            task = Task.query.filter(
                Task.user_id == user_id,
                Task.title.ilike(f'%{title}%')
            ).first()

        if not task:
            return {'success': False, 'error': f'未找到任务（id={task_id}, title={title}）'}

        old_status = task.status
        task.status = new_status
        db.session.commit()

        status_names = {'todo': '待办', 'in_progress': '进行中', 'done': '已完成', 'cancelled': '已取消'}
        return {
            'success': True,
            'task_id': task.id,
            'title': task.title,
            'message': f'任务"{task.title}"状态已从{status_names.get(old_status, old_status)}更新为{status_names.get(new_status, new_status)}'
        }
    except Exception as e:
        db.session.rollback()
        return {'success': False, 'error': str(e)}


def _exec_get_upcoming_deadlines(user_id, args):
    """执行：查询近N天内即将截止的任务"""
    from app.models.user_info import Task
    from datetime import datetime as _dt, timedelta
    import pytz

    days = args.get('days', 7)

    try:
        tz = pytz.timezone('Asia/Shanghai')
        now = _dt.now(tz).replace(tzinfo=None)
        cutoff = now + timedelta(days=days)

        tasks = Task.query.filter(
            Task.user_id == user_id,
            Task.deadline != None,
            Task.deadline >= now,
            Task.deadline <= cutoff,
            Task.status.in_(['todo', 'in_progress'])
        ).order_by(Task.deadline.asc()).all()

        priority_names = {1: '低', 2: '中', 3: '高', 4: '紧急'}
        task_list = [
            {
                'id': t.id,
                'title': t.title,
                'deadline': t.deadline.strftime('%Y-%m-%d %H:%M'),
                'priority': priority_names.get(t.priority, str(t.priority)),
                'category': t.category
            }
            for t in tasks
        ]

        if task_list:
            msg = f'未来{days}天内有{len(task_list)}个任务截止'
        else:
            msg = f'未来{days}天内没有截止任务'

        return {
            'success': True,
            'tasks': task_list,
            'count': len(task_list),
            'message': msg
        }
    except Exception as e:
        return {'success': False, 'error': str(e)}


def _exec_set_reminder_config(user_id, args):
    """执行：创建或更新用户的推送提醒配置"""
    from app.models.user_info import PushConfig, User
    from app.extensions import db

    advance_minutes = args.get('advance_minutes')
    is_enabled = args.get('is_enabled')

    try:
        cfg = PushConfig.query.filter_by(user_id=user_id).first()

        if cfg is None:
            user = User.query.get(user_id)
            cfg = PushConfig(
                user_id=user_id,
                channel='wecom',
                channel_user_id=user.wecom_userid if user else None,
                reminder_advance_minutes=advance_minutes if advance_minutes is not None else 30,
                is_enabled=is_enabled if is_enabled is not None else True
            )
            db.session.add(cfg)
            action = '创建'
        else:
            if advance_minutes is not None:
                cfg.reminder_advance_minutes = advance_minutes
            if is_enabled is not None:
                cfg.is_enabled = is_enabled
            action = '更新'

        db.session.commit()
        status = '已开启' if cfg.is_enabled else '已关闭'
        return {
            'success': True,
            'message': f'提醒配置{action}成功：{status}，提前 {cfg.reminder_advance_minutes} 分钟提醒'
        }
    except Exception as e:
        db.session.rollback()
        return {'success': False, 'error': str(e)}


def _exec_memory(memory_store, args):
    """执行：AI 调用记忆工具，读写 UserMemoryStore。"""
    if memory_store is None:
        return {'success': False, 'error': '记忆系统未初始化'}

    action     = args.get('action')
    store_type = args.get('target', 'memory')
    content    = args.get('content', '')
    old_text   = args.get('old_text', '')

    if action == 'add':
        return memory_store.add(store_type, content)
    elif action == 'replace':
        return memory_store.replace(store_type, old_text, content)
    elif action == 'remove':
        return memory_store.remove(store_type, old_text)
    else:
        return {'success': False, 'error': f'未知 action: {action}，支持 add / replace / remove'}


def _exec_search_history(user_id, args, current_conversation_id, provider):
    """
    执行：跨会话历史对话搜索（对齐 Hermes session_search）。

    - query 为空时返回最近会话列表（零 LLM 成本）
    - query 非空时 FULLTEXT 搜索 + LLM 并行摘要
    """
    from app.utils.session_search import session_search

    query = args.get('query', '') or ''
    limit = int(args.get('limit', 3))

    return session_search(
        user_id=user_id,
        query=query,
        current_conversation_id=current_conversation_id or 0,
        provider=provider,
        limit=limit,
    )


def _exec_fact_store(user_id, args):
    """执行：结构化事实库操作（对齐 Hermes HolographicMemoryProvider._handle_fact_store）。"""
    from app.utils.fact_store import handle_fact_store
    return handle_fact_store(user_id, args)


def _exec_fact_feedback(user_id, args):
    """执行：事实反馈评分，训练 trust_score（对齐 Hermes _handle_fact_feedback）。"""
    from app.utils.fact_store import handle_fact_feedback
    return handle_fact_feedback(user_id, args)


def _trigger_auto_extract(user_id: int, messages: list, provider) -> None:
    """
    会话结束后在后台线程中触发 LLM 自动事实提取。
    对齐 Hermes HolographicMemoryProvider.on_session_end()。

    - 不阻塞主线程（子线程执行）
    - 需要 Flask app context（用 app.app_context()）
    - 对话消息少于 4 条时跳过（太短没有提取价值）
    """
    user_msgs = [m for m in messages if m.get('role') == 'user']
    if len(user_msgs) < 2:
        return  # 对话太短，跳过

    import threading
    from flask import current_app

    app = current_app._get_current_object()

    def _run():
        with app.app_context():
            try:
                from app.utils.fact_store import auto_extract_facts
                added = auto_extract_facts(user_id, messages, provider)
                if added:
                    print(f"[AutoExtract] user_id={user_id} 提取 {len(added)} 条事实")
            except Exception as e:
                print(f"[AutoExtract] 后台提取失败 user_id={user_id}: {e}")

    t = threading.Thread(target=_run, daemon=True)
    t.start()


def _dispatch_dynamic_skill(user_id, tool_name, args, conversation_id=None):
    """
    处理数据库中定义的 http / workflow 类型技能。
    builtin 类型在上面已经硬编码处理，这里只处理动态类型。
    """
    try:
        from app.models.user_info import Skill
        skill = Skill.query.filter_by(name=tool_name, is_enabled=True).first()
        if not skill:
            return {'success': False, 'error': f'未知工具: {tool_name}'}

        if skill.executor_type == 'http':
            return _exec_http_skill(skill, args)

        elif skill.executor_type == 'workflow':
            return _exec_workflow_skill(user_id, skill, args, conversation_id=conversation_id)

        else:
            return {'success': False, 'error': f'不支持的 executor_type: {skill.executor_type}'}

    except Exception as e:
        return {'success': False, 'error': str(e)}


def _exec_http_skill(skill, args):
    """执行 HTTP 类型技能：调用外部 API"""
    import requests as _requests

    url = skill.executor_ref
    if not url:
        return {'success': False, 'error': 'HTTP 技能缺少 executor_ref（URL）'}

    try:
        resp = _requests.post(url, json=args, timeout=10)
        resp.raise_for_status()
        try:
            result = resp.json()
        except Exception:
            result = {'text': resp.text}
        return {'success': True, 'result': result}
    except Exception as e:
        return {'success': False, 'error': f'HTTP 请求失败: {e}'}


def _exec_workflow_skill(user_id, skill, initial_args, conversation_id=None):
    """
    执行 workflow 类型技能：按步骤顺序执行，每步输出作为下一步的 {input}。
    支持三种步骤类型：ai | tool | http
    """
    from app.models.user_info import Workflow
    from app.providers.minimax import MiniMaxProvider

    workflow = Workflow.query.filter_by(skill_id=skill.id).first()
    if not workflow:
        return {'success': False, 'error': f'技能"{skill.name}"没有关联的工作流定义'}

    steps = list(workflow.steps.order_by(None).all())
    steps.sort(key=lambda s: s.step_order)

    if not steps:
        return {'success': False, 'error': '工作流步骤为空'}

    # 初始输入：将 args 序列化为字符串作为第一步的 {input}
    current_input = json.dumps(initial_args, ensure_ascii=False)
    step_outputs = []

    for step in steps:
        config = step.config or {}
        step_type = step.step_type

        try:
            if step_type == 'ai':
                prompt_template = config.get('prompt', '{input}')
                prompt = prompt_template.replace('{input}', current_input)
                provider = MiniMaxProvider()
                reply, _ = provider.chat([{'role': 'user', 'content': prompt}])
                current_input = reply
                step_outputs.append({'step': step.step_order, 'type': 'ai', 'output': reply})

            elif step_type == 'tool':
                tool_name = config.get('tool_name')
                tool_args = config.get('args', {})
                # 支持在 args 里用 {input} 引用上一步输出
                tool_args_str = json.dumps(tool_args, ensure_ascii=False).replace('{input}', current_input)
                try:
                    tool_args = json.loads(tool_args_str)
                except Exception:
                    pass
                result = _dispatch_tool(user_id, tool_name, tool_args, conversation_id=conversation_id)
                current_input = json.dumps(result, ensure_ascii=False)
                step_outputs.append({'step': step.step_order, 'type': 'tool', 'output': result})

            elif step_type == 'http':
                url = config.get('url')
                method = config.get('method', 'POST').upper()
                headers = config.get('headers', {})
                import requests as _requests
                payload = {'input': current_input}
                if method == 'GET':
                    resp = _requests.get(url, params=payload, headers=headers, timeout=10)
                else:
                    resp = _requests.post(url, json=payload, headers=headers, timeout=10)
                resp.raise_for_status()
                try:
                    result = resp.json()
                except Exception:
                    result = {'text': resp.text}
                current_input = json.dumps(result, ensure_ascii=False)
                step_outputs.append({'step': step.step_order, 'type': 'http', 'output': result})

            else:
                return {'success': False, 'error': f'步骤 {step.step_order} 未知类型: {step_type}'}

        except Exception as e:
            return {
                'success': False,
                'error': f'步骤 {step.step_order}（{step_type}）执行失败: {e}',
                'completed_steps': step_outputs
            }

    return {
        'success': True,
        'final_output': current_input,
        'steps': step_outputs,
        'message': f'工作流"{workflow.name}"执行完成，共 {len(steps)} 步'
    }


# ============================================================
# 工具函数（保持向后兼容）
# ============================================================

def estimate_token_length(text):
    """估算文本的token长度"""
    chinese_chars = sum(1 for c in text if '\u4e00' <= c <= '\u9fff')
    english_words = len(text.split())
    return chinese_chars + english_words


def truncate_context(context, max_tokens=1000):
    """截断对话上下文，确保总token不超过上限"""
    total_tokens = 0
    truncated = []
    for msg in reversed(context):
        msg_tokens = estimate_token_length(msg['content'])
        if total_tokens + msg_tokens > max_tokens:
            continue
        truncated.append(msg)
        total_tokens += msg_tokens
    return list(reversed(truncated))


# ============================================================
# 以下函数保留供向后兼容，内部逻辑已由 Agent 架构替代
# ============================================================

def extract_weekly_task_info(text):
    """
    [兼容保留] 从对话中提取周表任务信息。
    新架构中由 generate_enhanced_ai_response 的 add_weekly_task 工具替代。
    """
    try:
        from app.providers.minimax import MiniMaxProvider
        provider = MiniMaxProvider()

        messages = [
            {
                'role': 'system',
                'content': (
                    '从对话中提取具体任务信息，输出 JSON 对象。'
                    '包含：title, description, time(YYYY-MM-DD HH:MM), duration(小时数), category。'
                    '没有符合条件的信息时输出 null。只输出 JSON，不加说明。'
                )
            },
            {'role': 'user', 'content': text}
        ]
        reply_text, _ = provider.chat(messages)

        result_str = reply_text.strip()
        if result_str.startswith("```"):
            result_str = result_str.split("\n", 1)[1]
            if result_str.endswith("```"):
                result_str = result_str[:-3]

        if result_str.strip() == "null":
            return None

        task_info = json.loads(result_str)

        if not task_info.get('title') or not task_info.get('time'):
            return None

        task_info.setdefault('duration', 1)
        task_info.setdefault('category', 'temporary')

        valid_categories = ['temporary', 'meeting', 'work', 'finance']
        if task_info.get('category') not in valid_categories:
            task_info['category'] = 'temporary'

        return task_info

    except Exception as e:
        print(f"任务信息提取错误: {e}")
        return None


def save_task_to_weekly(user_id, task_info):
    """
    [兼容保留] 将任务信息保存到周表。
    新架构中由 _exec_add_weekly_task 替代。
    """
    schedule_change_result = handle_schedule_change(user_id, task_info)
    if schedule_change_result['success']:
        return schedule_change_result

    from app.models import WeeklyTask, WeeklySchedule
    from app.extensions import db

    try:
        def build_time_slots():
            slots = []
            morning_starts = ['08:00', '08:30', '09:00', '09:30', '10:00', '10:30']
            for s in morning_starts:
                h, m = map(int, s.split(':'))
                end_m = m + 30
                end_h = h + (1 if end_m >= 60 else 0)
                end_m = end_m - 60 if end_m >= 60 else end_m
                slots.append(f"{s} - {end_h:02d}:{end_m:02d}")
            afternoon_starts = ['13:00', '13:30', '14:00', '14:30', '15:00', '15:30', '16:00', '16:30']
            for s in afternoon_starts:
                h, m = map(int, s.split(':'))
                end_m = m + 30
                end_h = h + (1 if end_m >= 60 else 0)
                end_m = end_m - 60 if end_m >= 60 else end_m
                slots.append(f"{s} - {end_h:02d}:{end_m:02d}")
            night_starts = ['18:30', '19:00', '19:30', '20:00', '20:30']
            for s in night_starts:
                h, m = map(int, s.split(':'))
                end_m = m + 30
                end_h = h + (1 if end_m >= 60 else 0)
                end_m = end_m - 60 if end_m >= 60 else end_m
                slots.append(f"{s} - {end_h:02d}:{end_m:02d}")
            return slots

        task_time = None
        if task_info.get('time'):
            try:
                task_time = datetime.strptime(task_info['time'], '%Y-%m-%d %H:%M')
            except ValueError:
                pass

        if not task_time:
            return {'success': False, 'error': 'No valid time found'}

        day_index = task_time.weekday()
        time_slots = build_time_slots()
        slot_index = -1

        for i, slot in enumerate(time_slots):
            start_time = slot.split(' - ')[0]
            start_hour, start_minute = map(int, start_time.split(':'))
            if task_time.hour == start_hour and task_time.minute == start_minute:
                slot_index = i
                break

        if slot_index == -1:
            return {'success': False, 'error': 'No suitable time slot found'}

        existing_task = WeeklyTask.query.filter_by(user_id=user_id, title=task_info['title']).first()
        if existing_task:
            task = existing_task
        else:
            task = WeeklyTask(user_id=user_id, title=task_info['title'], color='#EAD7FF')
            db.session.add(task)
            db.session.flush()

        duration = task_info.get('duration', 1)
        description = task_info.get('description', '')
        parsed_duration = parse_duration_from_description(description)
        if parsed_duration is not None:
            duration = parsed_duration

        if not ('到' in description or '至' in description or '-' in description or '~' in description):
            duration = min(duration, 1.0)

        duration = max(0.5, min(duration, 4.0))
        slots_needed = int(duration * 2)

        for i in range(slots_needed):
            current_slot = slot_index + i
            if current_slot >= len(time_slots):
                break

            existing_schedule = WeeklySchedule.query.filter_by(
                user_id=user_id, day_index=day_index, slot_index=current_slot
            ).first()

            if existing_schedule:
                existing_schedule.task_id = task.id
            else:
                schedule = WeeklySchedule(
                    user_id=user_id, task_id=task.id,
                    day_index=day_index, slot_index=current_slot
                )
                db.session.add(schedule)

        db.session.commit()
        return {'success': True, 'task_id': task.id}

    except Exception as e:
        db.session.rollback()
        print(f"保存任务到周表错误: {e}")
        return {'success': False, 'error': str(e)}


def handle_schedule_change(user_id, task_info):
    """处理日程变更，如'放假'、'休息'等，清空指定日期的安排"""
    from app.models import WeeklySchedule
    from app.extensions import db

    try:
        task_time = None
        if task_info.get('time'):
            try:
                task_time = datetime.strptime(task_info['time'], '%Y-%m-%d %H:%M')
            except ValueError:
                try:
                    task_time = datetime.strptime(task_info['time'], '%Y-%m-%d')
                except ValueError:
                    pass

        if not task_time:
            return {'success': False, 'error': 'No valid time found'}

        day_index = task_time.weekday()
        description = task_info.get('description', '').lower()
        change_keywords = ['放假', '休息', '取消', '空闲', 'free', 'off', 'break']

        if any(keyword in description for keyword in change_keywords):
            WeeklySchedule.query.filter_by(user_id=user_id, day_index=day_index).delete()
            db.session.commit()
            return {'success': True, 'message': f'Cleared all schedules for day {day_index}'}
        else:
            return {'success': False, 'error': 'Not a schedule change'}

    except Exception as e:
        db.session.rollback()
        print(f"处理日程变更错误: {e}")
        return {'success': False, 'error': str(e)}


def parse_duration_from_description(description):
    """从任务描述中解析时间段"""
    import re

    duration_pattern = r'持续\s*([半一二三四五六七八九十\d\.]+)\s*(小时|hrs?|h)'
    duration_match = re.search(duration_pattern, description)

    if duration_match:
        duration_text = duration_match.group(1)
        cn_num_map = {
            '零': 0, '一': 1, '二': 2, '三': 3, '四': 4, '五': 5,
            '六': 6, '七': 7, '八': 8, '九': 9, '十': 10,
            '十一': 11, '十二': 12, '十三': 13, '十四': 14, '十五': 15,
            '十六': 16, '十七': 17, '十八': 18, '十九': 19, '二十': 20
        }
        half_map = {
            '一个半': 1.5, '两个半': 2.5, '三个半': 3.5, '四个半': 4.5,
            '五个半': 5.5, '六个半': 6.5, '七个半': 7.5, '八个半': 8.5,
            '九个半': 9.5, '十个半': 10.5
        }
        if '半' in duration_text:
            if duration_text == '半':
                return 0.5
            for k, v in half_map.items():
                if k in duration_text:
                    return v
        if duration_text in cn_num_map:
            return float(cn_num_map[duration_text])
        try:
            return float(duration_text)
        except ValueError:
            pass

    chinese_time_pattern = r'([上下午早晚]?)([零一二三四五六七八九十]+)[点時](?:半|[一二三四五六七八九十]*)分?\s*到\s*([上下午早晚]?)([零一二三四五六七八九十]+)[点時](?:半|[一二三四五六七八九十]*)分?'
    chinese_match = re.search(chinese_time_pattern, description)

    if chinese_match:
        cn_num_map = {
            '零': 0, '一': 1, '二': 2, '三': 3, '四': 4, '五': 5,
            '六': 6, '七': 7, '八': 8, '九': 9, '十': 10,
            '十一': 11, '十二': 12, '十三': 13, '十四': 14, '十五': 15,
            '十六': 16, '十七': 17, '十八': 18, '十九': 19, '二十': 20,
            '二十一': 21, '二十二': 22, '二十三': 23, '二十四': 24
        }
        start_period = chinese_match.group(1)
        start_hour = cn_num_map.get(chinese_match.group(2), 0)
        end_period = chinese_match.group(3)
        end_hour = cn_num_map.get(chinese_match.group(4), 0)

        if '下午' in start_period or '晚' in start_period:
            if start_hour < 12:
                start_hour += 12
        if '下午' in end_period or '晚' in end_period:
            if end_hour < 12:
                end_hour += 12

        duration = end_hour - start_hour if end_hour >= start_hour else (24 - start_hour) + end_hour
        if duration > 0:
            return float(duration)

    time_pattern = r'(\d{1,2}):(\d{2})\s*到\s*(\d{1,2}):(\d{2})'
    time_match = re.search(time_pattern, description)

    if time_match:
        start_total = int(time_match.group(1)) * 60 + int(time_match.group(2))
        end_total = int(time_match.group(3)) * 60 + int(time_match.group(4))
        diff = end_total - start_total if end_total >= start_total else (24 * 60 - start_total) + end_total
        if diff > 0:
            return diff / 60.0

    return None


# ============================================================
# 阶段十一：财务模块工具执行函数
# ============================================================

def _get_or_create_default_account(user_id: int):
    """获取或创建用户默认账户（现金），内部辅助函数。"""
    from app.models.user_info import FinanceAccount, beijing_time
    from app.extensions import db
    acc = FinanceAccount.query.filter_by(user_id=user_id, is_default=True).first()
    if not acc:
        acc = FinanceAccount.query.filter_by(user_id=user_id).first()
    if not acc:
        acc = FinanceAccount(
            user_id=user_id, name='默认账户', type='cash',
            is_default=True, created_at=beijing_time(), updated_at=beijing_time()
        )
        db.session.add(acc)
        db.session.flush()
    return acc


def _exec_record_finance_v2(user_id: int, args: dict) -> dict:
    """记录一笔财务流水到独立 finance_records 表。"""
    from app.models.user_info import FinanceAccount, FinanceRecord, beijing_time
    from app.extensions import db
    from datetime import date as _date, datetime as _dt
    import re

    title    = args.get('title', '财务记录')
    amount   = args.get('amount')
    category = args.get('category', 'other_expense')
    sub_cat  = args.get('sub_category')
    date_str = args.get('transaction_date')
    note     = args.get('note', '')
    acc_name = args.get('account_name')

    if amount is None:
        return {'success': False, 'error': '缺少 amount 参数'}

    tx_date = _date.today()
    if date_str and re.match(r'^\d{4}-\d{2}-\d{2}$', str(date_str)):
        try:
            tx_date = _dt.strptime(date_str, '%Y-%m-%d').date()
        except ValueError:
            pass

    try:
        account = None
        if acc_name:
            account = FinanceAccount.query.filter_by(user_id=user_id, name=acc_name).first()
        if account is None:
            account = _get_or_create_default_account(user_id)

        record = FinanceRecord(
            user_id=user_id,
            account_id=account.id if account else None,
            title=title,
            amount=float(amount),
            category=category,
            sub_category=sub_cat,
            transaction_date=tx_date,
            note=note,
            created_at=beijing_time(),
            updated_at=beijing_time(),
        )
        db.session.add(record)
        db.session.commit()

        tx_type = '收入' if float(amount) >= 0 else '支出'
        return {
            'success': True,
            'id': record.id,
            'message': f'已记录{tx_type}：{title}，金额 {abs(float(amount))} 元，日期 {tx_date}，分类 {category}'
        }
    except Exception as e:
        db.session.rollback()
        return {'success': False, 'error': str(e)}


def _exec_query_finance_summary(user_id: int, args: dict) -> dict:
    """查询财务汇总：支持饼图/柱状图/流水/预算视角。"""
    from app.models.user_info import FinanceRecord, FinanceBudget
    from datetime import date as _date, datetime as _dt
    import calendar

    view       = args.get('view', 'pie')
    month_str  = args.get('month')
    category_f = args.get('category')
    send_chart = args.get('send_feishu_chart', False)

    today = _date.today()
    if month_str:
        try:
            y, m = map(int, month_str.split('-'))
        except Exception:
            y, m = today.year, today.month
    else:
        y, m = today.year, today.month

    first_day = _date(y, m, 1)
    last_day  = _date(y, m, calendar.monthrange(y, m)[1])

    q = FinanceRecord.query.filter(
        FinanceRecord.user_id == user_id,
        FinanceRecord.transaction_date >= first_day,
        FinanceRecord.transaction_date <= last_day,
    )
    if category_f:
        q = q.filter(FinanceRecord.category == category_f)
    records = q.order_by(FinanceRecord.transaction_date.desc()).all()

    total_income  = sum(r.amount for r in records if r.amount > 0)
    total_expense = sum(r.amount for r in records if r.amount < 0)

    if view == 'pie':
        cat_map: dict = {}
        for r in records:
            if r.amount < 0:
                cat_map[r.category] = cat_map.get(r.category, 0) + abs(r.amount)
        pie_data = [{'category': k, 'value': round(v, 2)}
                    for k, v in sorted(cat_map.items(), key=lambda x: -x[1])]
        result = {
            'success': True,
            'month': f'{y:04d}-{m:02d}',
            'total_income': round(total_income, 2),
            'total_expense': round(abs(total_expense), 2),
            'net': round(total_income + total_expense, 2),
            'pie_data': pie_data,
            'record_count': len(records),
        }

    elif view == 'bar':
        bar_data = []
        for delta in range(5, -1, -1):
            mm = m - delta
            yy = y
            while mm <= 0:
                mm += 12; yy -= 1
            fd = _date(yy, mm, 1)
            ld = _date(yy, mm, calendar.monthrange(yy, mm)[1])
            recs = FinanceRecord.query.filter(
                FinanceRecord.user_id == user_id,
                FinanceRecord.transaction_date >= fd,
                FinanceRecord.transaction_date <= ld,
            ).all()
            bar_data.append({
                'month': f'{yy:04d}-{mm:02d}',
                'income':  round(sum(r.amount for r in recs if r.amount > 0), 2),
                'expense': round(abs(sum(r.amount for r in recs if r.amount < 0)), 2),
            })
        result = {'success': True, 'bar_data': bar_data}

    elif view == 'list':
        result = {
            'success': True,
            'month': f'{y:04d}-{m:02d}',
            'total_income': round(total_income, 2),
            'total_expense': round(abs(total_expense), 2),
            'records': [
                {'id': r.id, 'title': r.title, 'amount': r.amount,
                 'category': r.category, 'date': str(r.transaction_date), 'note': r.note or ''}
                for r in records[:20]
            ],
        }

    elif view == 'budget':
        from app.models.user_info import FinanceBudget
        budgets = FinanceBudget.query.filter_by(user_id=user_id, is_enabled=True).all()
        budget_status = []
        for b in budgets:
            spent = abs(sum(
                r.amount for r in records
                if r.category == b.category and r.amount < 0
            ))
            budget_status.append({
                'category': b.category,
                'monthly_limit': b.monthly_limit,
                'spent': round(spent, 2),
                'ratio': round(spent / b.monthly_limit, 3) if b.monthly_limit else 0,
                'alert': spent / b.monthly_limit >= b.alert_threshold if b.monthly_limit else False,
            })
        result = {'success': True, 'month': f'{y:04d}-{m:02d}', 'budgets': budget_status}

    else:
        return {'success': False, 'error': f'未知 view 类型: {view}'}

    if send_chart and result.get('success'):
        result['_feishu_chart_requested'] = True

    return result


def _exec_manage_finance(user_id: int, args: dict) -> dict:
    """财务数据管理：账户/预算/目标/记录的 CRUD。"""
    from app.models.user_info import (
        FinanceAccount, FinanceRecord, FinanceBudget, FinanceGoal, beijing_time
    )
    from app.extensions import db
    from datetime import datetime as _dt

    action = args.get('action', '')

    try:
        if action == 'get_records':
            recs = FinanceRecord.query.filter_by(user_id=user_id)\
                .order_by(FinanceRecord.transaction_date.desc()).limit(20).all()
            return {'success': True, 'records': [
                {'id': r.id, 'title': r.title, 'amount': r.amount,
                 'category': r.category, 'date': str(r.transaction_date)}
                for r in recs
            ]}

        elif action == 'delete_record':
            rid = args.get('record_id')
            r = FinanceRecord.query.filter_by(id=rid, user_id=user_id).first()
            if not r:
                return {'success': False, 'error': '记录不存在'}
            db.session.delete(r)
            db.session.commit()
            return {'success': True, 'message': f'已删除记录 #{rid}'}

        elif action == 'update_record':
            rid = args.get('record_id')
            updates = args.get('updates', {})
            r = FinanceRecord.query.filter_by(id=rid, user_id=user_id).first()
            if not r:
                return {'success': False, 'error': '记录不存在'}
            allowed = {'title', 'amount', 'category', 'sub_category', 'transaction_date', 'note'}
            for k, v in updates.items():
                if k in allowed:
                    if k == 'transaction_date' and isinstance(v, str):
                        v = _dt.strptime(v, '%Y-%m-%d').date()
                    setattr(r, k, v)
            r.updated_at = beijing_time()
            db.session.commit()
            return {'success': True, 'message': f'记录 #{rid} 已更新'}

        elif action == 'get_accounts':
            accs = FinanceAccount.query.filter_by(user_id=user_id).all()
            return {'success': True, 'accounts': [
                {'id': a.id, 'name': a.name, 'type': a.type,
                 'balance': a.balance, 'is_default': a.is_default}
                for a in accs
            ]}

        elif action == 'set_budget':
            cat   = args.get('category')
            limit = args.get('monthly_limit')
            if not cat or limit is None:
                return {'success': False, 'error': '缺少 category 或 monthly_limit'}
            b = FinanceBudget.query.filter_by(user_id=user_id, category=cat).first()
            if b:
                b.monthly_limit = float(limit)
            else:
                b = FinanceBudget(user_id=user_id, category=cat, monthly_limit=float(limit))
                db.session.add(b)
            db.session.commit()
            return {'success': True, 'message': f'{cat} 预算已设为 {limit} 元/月'}

        elif action == 'get_goals':
            goals = FinanceGoal.query.filter_by(user_id=user_id, status='active').all()
            return {'success': True, 'goals': [
                {'id': g.id, 'title': g.title, 'target': g.target_amount,
                 'current': g.current_amount,
                 'deadline': str(g.deadline) if g.deadline else None}
                for g in goals
            ]}

        elif action == 'set_goal':
            title  = args.get('goal_title')
            target = args.get('target_amount')
            if not title or target is None:
                return {'success': False, 'error': '缺少 goal_title 或 target_amount'}
            deadline_str = args.get('deadline')
            deadline = None
            if deadline_str:
                try:
                    deadline = _dt.strptime(deadline_str, '%Y-%m-%d').date()
                except ValueError:
                    pass
            g = FinanceGoal(
                user_id=user_id, title=title, target_amount=float(target),
                deadline=deadline, created_at=beijing_time(), updated_at=beijing_time()
            )
            db.session.add(g)
            db.session.commit()
            return {'success': True, 'message': f'财务目标《{title}》已创建，目标 {target} 元'}

        elif action == 'update_goal_progress':
            gid     = args.get('record_id')
            current = args.get('current_amount')
            g = FinanceGoal.query.filter_by(id=gid, user_id=user_id).first()
            if not g:
                return {'success': False, 'error': '目标不存在'}
            g.current_amount = float(current)
            g.updated_at = beijing_time()
            if g.current_amount >= g.target_amount:
                g.status = 'achieved'
            db.session.commit()
            return {'success': True, 'message': f'目标进度已更新：{current}/{g.target_amount}'}

        else:
            return {'success': False, 'error': f'未知 action: {action}'}

    except Exception as e:
        db.session.rollback()
        return {'success': False, 'error': str(e)}
