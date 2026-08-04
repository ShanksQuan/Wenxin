"""
飞书财务图表卡片构建器。

提供：
  build_finance_pie_card(summary_data, month)   → 支出分类饼图卡片 JSON
  build_finance_bar_card(bar_data)              → 近6个月收支柱状图卡片 JSON
  build_finance_edit_card(record)               → 单条流水编辑卡片 JSON
  send_finance_chart(open_id, summary_data, chart_type, receive_id_type)

飞书卡片 chart 组件文档：
  https://open.feishu.cn/document/uAjLw4CM/ukzMukzMukzM/feishu-cards/chart-elements
"""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# 分类中文名映射
_CATEGORY_LABEL: Dict[str, str] = {
    # 收入
    'salary': '工资',
    'freelance': '兼职',
    'investment_income': '投资收益',
    'other_income': '其他收入',
    # 支出
    'food': '餐饮',
    'grocery': '超市',
    'rent': '房租',
    'utilities': '水电',
    'transport': '交通',
    'taxi': '打车',
    'fuel': '加油',
    'shopping': '购物',
    'clothing': '服装',
    'electronics': '数码',
    'daily': '日用品',
    'entertainment': '娱乐',
    'travel': '旅行',
    'game': '游戏',
    'medical': '医疗',
    'fitness': '健身',
    'education': '学习',
    'books': '书籍',
    'course': '课程培训',
    'social': '社交',
    'gift': '礼品',
    'other_expense': '其他支出',
}


def _label(category: str) -> str:
    return _CATEGORY_LABEL.get(category, category)


def build_finance_pie_card(summary: dict) -> dict:
    """
    构建支出分类饼图卡片。
    summary 结构来自 _exec_query_finance_summary(view='pie') 的返回值。
    """
    month        = summary.get('month', '')
    total_in     = summary.get('total_income', 0)
    total_out    = summary.get('total_expense', 0)
    net          = summary.get('net', 0)
    pie_data_raw = summary.get('pie_data', [])

    # 把 category 换成中文 label
    pie_values = [
        {'category': _label(item['category']), 'value': item['value']}
        for item in pie_data_raw
        if item.get('value', 0) > 0
    ]

    net_text = f"+{net:.2f}" if net >= 0 else f"{net:.2f}"
    net_color = "green" if net >= 0 else "red"

    card = {
        "config": {"wide_screen_mode": True},
        "header": {
            "title": {"tag": "plain_text", "content": f"📊 {month} 收支分析"},
            "template": "blue"
        },
        "elements": []
    }
    elements = card["elements"]

    # 汇总数字行
    elements.append({
        "tag": "column_set",
        "flex_mode": "stretch",
        "columns": [
            {
                "tag": "column", "width": "weighted", "weight": 1,
                "elements": [{"tag": "div", "text": {
                    "tag": "lark_md",
                    "content": f"**收入**\n<font color='green'>¥{total_in:.2f}</font>"
                }}]
            },
            {
                "tag": "column", "width": "weighted", "weight": 1,
                "elements": [{"tag": "div", "text": {
                    "tag": "lark_md",
                    "content": f"**支出**\n<font color='red'>¥{total_out:.2f}</font>"
                }}]
            },
            {
                "tag": "column", "width": "weighted", "weight": 1,
                "elements": [{"tag": "div", "text": {
                    "tag": "lark_md",
                    "content": f"**结余**\n<font color='{net_color}'>¥{net_text}</font>"
                }}]
            },
        ]
    })

    elements.append({"tag": "hr"})

    # 饼图（只有在有数据时才加 chart 组件）
    if pie_values:
        elements.append({
            "tag": "chart",
            "chart_spec": {
                "type": "pie",
                "data": {"values": pie_values},
                "color": {"field": "category"},
                "value": {"field": "value"},
                "title": {"text": "支出分布"},
                "legend": {"orient": "right"},
                "tooltip": {"visible": True}
            },
            "height": "medium"
        })

        elements.append({"tag": "hr"})

        # 分类明细文字列表
        detail_lines = "\n".join(
            f"**{_label(item['category'])}**  ¥{item['value']:.2f}"
            for item in pie_data_raw[:8]
        )
        elements.append({
            "tag": "div",
            "text": {"tag": "lark_md", "content": f"**支出明细**\n{detail_lines}"}
        })
    else:
        elements.append({
            "tag": "div",
            "text": {"tag": "lark_md", "content": f"**{month} 暂无支出记录**"}
        })

    elements.append({"tag": "hr"})

    # 操作按钮
    elements.append({
        "tag": "action",
        "actions": [
            {
                "tag": "button",
                "text": {"tag": "plain_text", "content": "查看流水"},
                "type": "default",
                "value": {"action": "finance_list", "month": month}
            },
            {
                "tag": "button",
                "text": {"tag": "plain_text", "content": "月度趋势"},
                "type": "default",
                "value": {"action": "finance_bar", "month": month}
            },
            {
                "tag": "button",
                "text": {"tag": "plain_text", "content": "预算状态"},
                "type": "default",
                "value": {"action": "finance_budget", "month": month}
            },
        ]
    })

    return card


def build_finance_bar_card(bar_data: list, current_month: str = '') -> dict:
    """
    构建近6个月收支柱状图卡片。
    bar_data: [{'month': 'YYYY-MM', 'income': float, 'expense': float}, ...]
    """
    # 转换为飞书双系列 bar chart 需要的 values 格式
    chart_values = []
    for item in bar_data:
        m = item['month']
        chart_values.append({'month': m, 'type': '收入', 'amount': item['income']})
        chart_values.append({'month': m, 'type': '支出', 'amount': item['expense']})

    card = {
        "config": {"wide_screen_mode": True},
        "header": {
            "title": {"tag": "plain_text", "content": "📈 近6个月收支趋势"},
            "template": "indigo"
        },
        "elements": [
            {
                "tag": "chart",
                "chart_spec": {
                    "type": "bar",
                    "data": {"values": chart_values},
                    "x_field": "month",
                    "y_field": "amount",
                    "series_field": "type",
                    "bar": {"style": {"cornerRadius": 4}},
                    "title": {"text": "收支趋势（元）"},
                    "legend": {"orient": "top"},
                    "tooltip": {"visible": True}
                },
                "height": "medium"
            },
            {"tag": "hr"},
            {
                "tag": "action",
                "actions": [
                    {
                        "tag": "button",
                        "text": {"tag": "plain_text", "content": "查看本月饼图"},
                        "type": "default",
                        "value": {"action": "finance_pie", "month": current_month}
                    }
                ]
            }
        ]
    }
    return card


def build_finance_list_card(records: list, month: str, total_income: float, total_expense: float) -> dict:
    """构建流水列表卡片（最多显示10条，带删除按钮）。"""

    lines = []
    for r in records[:10]:
        sign = '+' if r['amount'] > 0 else ''
        color = 'green' if r['amount'] > 0 else 'red'
        lines.append(
            f"**{r['title']}**  <font color='{color}'>{sign}{r['amount']:.2f}</font>  "
            f"`{_label(r['category'])}`  {r['date']}"
        )
    content = "\n\n".join(lines) if lines else "暂无流水记录"

    card = {
        "config": {"wide_screen_mode": True},
        "header": {
            "title": {"tag": "plain_text", "content": f"📋 {month} 流水明细"},
            "template": "green" if total_income >= total_expense else "orange"
        },
        "elements": [
            {
                "tag": "div",
                "text": {
                    "tag": "lark_md",
                    "content": f"收入 **¥{total_income:.2f}**  |  支出 **¥{total_expense:.2f}**"
                }
            },
            {"tag": "hr"},
            {"tag": "div", "text": {"tag": "lark_md", "content": content}},
            {"tag": "hr"},
            {
                "tag": "action",
                "actions": [
                    {
                        "tag": "button",
                        "text": {"tag": "plain_text", "content": "分类饼图"},
                        "type": "default",
                        "value": {"action": "finance_pie", "month": month}
                    }
                ]
            }
        ]
    }
    return card


def build_finance_budget_card(budgets: list, month: str) -> dict:
    """构建预算执行状态卡片。"""
    lines = []
    for b in budgets:
        pct = int(b['ratio'] * 100)
        bar = '█' * min(pct // 10, 10) + '░' * (10 - min(pct // 10, 10))
        status = '⚠️ 超预警' if b['alert'] else '✅ 正常'
        lines.append(
            f"**{_label(b['category'])}**  {status}\n"
            f"`{bar}` {pct}%  ¥{b['spent']:.0f} / ¥{b['monthly_limit']:.0f}"
        )
    content = "\n\n".join(lines) if lines else "暂无预算配置，请先告知我各分类的月度预算金额"

    return {
        "config": {"wide_screen_mode": True},
        "header": {
            "title": {"tag": "plain_text", "content": f"💰 {month} 预算执行"},
            "template": "yellow"
        },
        "elements": [
            {"tag": "div", "text": {"tag": "lark_md", "content": content}},
            {"tag": "hr"},
            {
                "tag": "action",
                "actions": [
                    {
                        "tag": "button",
                        "text": {"tag": "plain_text", "content": "查看支出饼图"},
                        "type": "default",
                        "value": {"action": "finance_pie", "month": month}
                    }
                ]
            }
        ]
    }


def send_finance_chart(
    open_id: str,
    summary: dict,
    chart_type: str = 'pie',
    receive_id_type: str = 'open_id',
) -> bool:
    """
    根据 summary 数据发送对应的飞书图表卡片。
    chart_type: 'pie' | 'bar' | 'list' | 'budget'
    返回是否发送成功。
    """
    try:
        from app.channels.feishu import send_card

        if chart_type == 'pie':
            card = build_finance_pie_card(summary)
        elif chart_type == 'bar':
            card = build_finance_bar_card(
                summary.get('bar_data', []),
                current_month=summary.get('month', '')
            )
        elif chart_type == 'list':
            card = build_finance_list_card(
                summary.get('records', []),
                summary.get('month', ''),
                summary.get('total_income', 0),
                summary.get('total_expense', 0),
            )
        elif chart_type == 'budget':
            card = build_finance_budget_card(
                summary.get('budgets', []),
                summary.get('month', '')
            )
        else:
            logger.warning("[FinanceCard] 未知 chart_type: %s", chart_type)
            return False

        send_card(open_id, card, receive_id_type=receive_id_type)
        return True

    except Exception as e:
        logger.error("[FinanceCard] 发送失败: %s", e)
        return False
