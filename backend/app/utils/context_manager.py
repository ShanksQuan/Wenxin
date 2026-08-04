"""
ContextManager — 对齐 Hermes context_compressor.py 的完整实现

原版三层压缩架构（hermes-agent/agent/context_compressor.py）：
  Layer 1: 剪除旧工具结果（无 LLM 调用，零延迟）
  Layer 2: LLM 结构化摘要中间轮次（支持迭代更新）
  Layer 3: 会话分裂（Wenxin 用 MySQL conversations 天然支持，本层跳过）

附加功能（对齐 hermes-agent/tools/tool_result_storage.py）：
  - 单条工具结果大小限制
  - 单次 Turn 工具结果总预算

附加功能（对齐 hermes-agent/run_agent.py）：
  - IterationBudget：线程安全的迭代次数计数器
  - 预检压缩（进入主循环前检查）
  - 预算耗尽时的 Grace Call 机制
  - 系统提示缓存（Frozen Snapshot，保护 prefix cache）
"""

import json
import math
import os
import sys
import threading
import time
from typing import Optional

# 修复 Windows 控制台中文输出编码
if sys.stdout and hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass


# ══════════════════════════════════════════════════════════════════════════════
# 常量（对齐 Hermes 默认值）
# ══════════════════════════════════════════════════════════════════════════════

# 上下文字符估算上限（~80K chars ≈ 20K tokens，对应 50% 典型上下文窗口）
CONTEXT_CHAR_LIMIT: int = 80_000

# 压缩触发阈值（达到上限的 85% 时触发）
COMPRESS_THRESHOLD_RATIO: float = 0.85

# 始终保护的首部消息数（system prompt + 首次交互）
PROTECT_FIRST_N: int = 3

# 始终保护的尾部消息数（最近 N 条，不参与压缩）
PROTECT_LAST_N: int = 20

# 单条工具结果字符上限（超出则截断/摘要）
TOOL_RESULT_MAX_CHARS: int = 8_000

# 单次 Turn 所有工具结果字符总预算
TOOL_RESULT_TURN_BUDGET: int = 100_000

# LLM 摘要失败后的冷却时间（秒）—— 对齐 Hermes 600s
SUMMARY_COOLDOWN_SECONDS: int = 600

# 摘要目标字符数（对齐 Hermes summary_target_ratio=0.20）
SUMMARY_TARGET_CHARS: int = 3_000
SUMMARY_MAX_CHARS: int = 6_000

# 每条消息序列化供摘要时的字符截断上限（对齐 Hermes 6000 chars per message）
SERIALIZE_MAX_CHARS_PER_MSG: int = 4_000

# 工具参数序列化截断上限（对齐 Hermes 1500 chars）
SERIALIZE_MAX_TOOL_ARGS: int = 1_000

# 旧工具结果占位符（对齐 Hermes _PRUNED_TOOL_PLACEHOLDER）
PRUNED_TOOL_PLACEHOLDER: str = "[旧工具结果已清除以节省上下文空间]"

# 摘要头部说明（对齐 Hermes SUMMARY_PREFIX）
SUMMARY_PREFIX: str = (
    "[上下文压缩摘要 — 仅供参考]\n"
    "以下是早期对话轮次的压缩摘要。这是从上一个上下文窗口传递的背景信息，"
    "请勿重复执行摘要中已完成的操作，直接基于当前对话继续。\n\n"
)

# 最大迭代次数（对齐 Hermes max_iterations=90，对话场景取 15）
MAX_ITERATIONS: int = 5


# ══════════════════════════════════════════════════════════════════════════════
# 工具函数
# ══════════════════════════════════════════════════════════════════════════════

def estimate_chars(messages: list) -> int:
    """估算消息列表总字符数（模型无关，对齐 Hermes char-based estimate）。"""
    total = 0
    for m in messages:
        c = m.get("content") or ""
        if isinstance(c, str):
            total += len(c)
        elif isinstance(c, list):
            total += sum(len(str(p)) for p in c)
        # tool_calls JSON 也计入
        if m.get("tool_calls"):
            total += len(json.dumps(m["tool_calls"], ensure_ascii=False))
    return total


def _serialize_message_for_summary(msg: dict) -> str:
    """将单条消息序列化为供 LLM 摘要阅读的文本，带截断。"""
    role = msg.get("role", "")
    content = msg.get("content") or ""
    if isinstance(content, list):
        content = " ".join(str(p) for p in content)

    # 截断正文（保留前 3000 + 末尾 800，对齐 Hermes 4000+1500 策略）
    if len(content) > SERIALIZE_MAX_CHARS_PER_MSG:
        keep_front = SERIALIZE_MAX_CHARS_PER_MSG - 800
        content = content[:keep_front] + "\n...[内容截断]...\n" + content[-800:]

    if role == "assistant" and msg.get("tool_calls"):
        tool_names = []
        for tc in msg["tool_calls"]:
            name = tc.get("function", {}).get("name", "?")
            raw_args = tc.get("function", {}).get("arguments", "")
            args_str = raw_args[:SERIALIZE_MAX_TOOL_ARGS] if isinstance(raw_args, str) else ""
            tool_names.append(f"{name}({args_str})")
        return f"[assistant] 调用工具: {'; '.join(tool_names)}\n{content}"
    elif role == "tool":
        tool_name = msg.get("name", "")
        prefix = f"[工具结果:{tool_name}]" if tool_name else "[工具结果]"
        return f"{prefix} {content}"
    else:
        return f"[{role}] {content}"


# ══════════════════════════════════════════════════════════════════════════════
# Layer 1：剪除旧工具结果（无 LLM 调用）
# 对齐 Hermes context_compressor.py _prune_old_tool_results (lines 186-241)
# ══════════════════════════════════════════════════════════════════════════════

def _prune_old_tool_results(messages: list) -> tuple:
    """
    从头部向尾部方向，将超出保护区的工具结果内容替换为占位符。
    保护区：前 PROTECT_FIRST_N 条 + 末尾 PROTECT_LAST_N 条。

    返回 (new_messages, pruned_count)。
    """
    total = len(messages)
    min_required = PROTECT_FIRST_N + PROTECT_LAST_N + 1
    if total <= min_required:
        return messages, 0

    # 计算尾部保护边界：从尾部累计字符，直到超过保护预算
    tail_budget = CONTEXT_CHAR_LIMIT * 0.3  # 尾部保护预算 = 30% 上限
    tail_chars = 0
    tail_cutoff = total  # 尾部从哪条开始不动
    for i in range(total - 1, PROTECT_FIRST_N - 1, -1):
        sz = estimate_chars([messages[i]])
        if tail_chars + sz > tail_budget and (total - i) >= PROTECT_LAST_N:
            tail_cutoff = i + 1
            break
        tail_chars += sz
    # 确保至少保护末尾 PROTECT_LAST_N 条
    tail_cutoff = min(tail_cutoff, total - PROTECT_LAST_N)
    tail_cutoff = max(tail_cutoff, PROTECT_FIRST_N)

    pruned_count = 0
    new_messages = []
    for i, msg in enumerate(messages):
        if (i >= PROTECT_FIRST_N
                and i < tail_cutoff
                and msg.get("role") == "tool"
                and isinstance(msg.get("content"), str)
                and len(msg["content"]) > 200
                and msg["content"] != PRUNED_TOOL_PLACEHOLDER):
            new_msg = dict(msg)
            new_msg["content"] = PRUNED_TOOL_PLACEHOLDER
            new_messages.append(new_msg)
            pruned_count += 1
        else:
            new_messages.append(msg)

    return new_messages, pruned_count


# ══════════════════════════════════════════════════════════════════════════════
# Layer 2：LLM 结构化摘要
# 对齐 Hermes context_compressor.py _generate_summary (lines 318-483)
# ══════════════════════════════════════════════════════════════════════════════

_summary_cooldown_until: float = 0.0  # 模块级冷却计时器


def _generate_summary(middle_messages: list, provider, previous_summary: Optional[str] = None) -> Optional[str]:
    """
    调用 LLM 对中间轮次生成结构化摘要。支持迭代更新（传入上一次摘要）。
    失败时触发冷却计时器，返回 None。

    对齐 Hermes _generate_summary (lines 318-483)。
    """
    global _summary_cooldown_until

    if not middle_messages:
        return None

    # 序列化中间轮次
    serialized_parts = [_serialize_message_for_summary(m) for m in middle_messages]
    conversation_text = "\n\n".join(serialized_parts)

    # 总字符防爆：供给 LLM 的序列化内容最多 20K 字符
    if len(conversation_text) > 20_000:
        conversation_text = conversation_text[:10_000] + "\n...[中间内容省略]...\n" + conversation_text[-8_000:]

    # 结构化摘要模板（对齐 Hermes 的 10 个 section）
    if previous_summary:
        # 迭代更新模式（对齐 Hermes lines 406-420）
        prompt = f"""你是一个对话摘要助手。请根据新的对话轮次，更新已有摘要。

【已有摘要】
{previous_summary}

【新增对话轮次】
{conversation_text}

请更新摘要，将已完成的"进行中"事项移入"已完成"，将已回答的问题移入"已解决"。
输出格式严格如下（Markdown），不超过 {SUMMARY_MAX_CHARS} 字符：

## 目标
（用户本次会话的核心目标）

## 约束与偏好
（用户的特殊要求、偏好、不喜欢的做法）

## 进度
### 已完成
- （已成功执行的操作）
### 进行中
- （已开始但未完成的任务）
### 受阻
- （遇到错误或等待用户的事项）

## 关键决策
（重要的选择和原因）

## 已解决的问题
（用户曾提问且已回答的问题）

## 待处理的用户请求
（用户明确要求但尚未完成的事项）

## 相关数据与文件
（对话中提到的关键数据、任务 ID、金额等）

## 剩余工作
（接下来需要完成的事项）

## 关键上下文
（影响后续对话的重要背景信息）

## 工具使用模式
（本次会话中发现的有效工具组合或模式）"""
    else:
        # 首次摘要
        prompt = f"""你是一个对话摘要助手。请对以下对话历史生成结构化摘要。

【对话历史】
{conversation_text}

输出格式严格如下（Markdown），不超过 {SUMMARY_MAX_CHARS} 字符：

## 目标
（用户本次会话的核心目标）

## 约束与偏好
（用户的特殊要求、偏好、不喜欢的做法）

## 进度
### 已完成
- （已成功执行的操作）
### 进行中
- （已开始但未完成的任务）
### 受阻
- （遇到错误或等待用户的事项）

## 关键决策
（重要的选择和原因）

## 已解决的问题
（用户曾提问且已回答的问题）

## 待处理的用户请求
（用户明确要求但尚未完成的事项）

## 相关数据与文件
（对话中提到的关键数据、任务 ID、金额等）

## 剩余工作
（接下来需要完成的事项）

## 关键上下文
（影响后续对话的重要背景信息）

## 工具使用模式
（本次会话中发现的有效工具组合或模式）"""

    try:
        reply, _ = provider.chat([{"role": "user", "content": prompt}])

        if not reply or len(reply.strip()) < 80:
            raise ValueError(f"摘要内容过短或为空: {reply!r}")

        return reply.strip()

    except Exception as e:
        _summary_cooldown_until = time.time() + SUMMARY_COOLDOWN_SECONDS
        print(f"[ContextManager] LLM 摘要失败，冷却 {SUMMARY_COOLDOWN_SECONDS}s: {e}")
        return None


# ══════════════════════════════════════════════════════════════════════════════
# ContextCompressor 主类
# 对齐 Hermes context_compressor.py ContextCompressor class
# ══════════════════════════════════════════════════════════════════════════════

class ContextCompressor:
    """
    完整三层上下文压缩器。

    使用方式：
        compressor = ContextCompressor()
        messages = compressor.compress(messages, provider)
    """

    def __init__(self,
                 char_limit: int = CONTEXT_CHAR_LIMIT,
                 threshold_ratio: float = COMPRESS_THRESHOLD_RATIO):
        self.char_limit = char_limit
        self.threshold_chars = int(char_limit * threshold_ratio)
        self._previous_summary: Optional[str] = None  # 用于迭代更新

    @property
    def protect_first_n(self) -> int:
        return PROTECT_FIRST_N

    @property
    def protect_last_n(self) -> int:
        return PROTECT_LAST_N

    def should_compress(self, current_chars: int) -> bool:
        """是否需要触发压缩。对齐 Hermes should_compress (line 177)。"""
        return current_chars >= self.threshold_chars

    def compress(self, messages: list, provider=None) -> tuple:
        """
        执行压缩流程：Layer 1 → Layer 2。
        返回 (compressed_messages, was_compressed: bool)。

        对齐 Hermes compress method (lines 666-820)。
        """
        global _summary_cooldown_until

        current_chars = estimate_chars(messages)
        if not self.should_compress(current_chars):
            return messages, False

        print(f"[ContextManager] 触发压缩: {current_chars:,}/{self.threshold_chars:,} 字符")
        original_len = len(messages)

        # ── Layer 1: 剪除旧工具结果 ──────────────────────────────────
        messages, pruned = _prune_old_tool_results(messages)
        if pruned > 0:
            print(f"[ContextManager] Layer1: 剪除 {pruned} 条旧工具结果")

        after_l1_chars = estimate_chars(messages)
        if after_l1_chars < self.threshold_chars:
            print(f"[ContextManager] Layer1 后降至 {after_l1_chars:,} 字符，无需 Layer2")
            return messages, True

        # ── Layer 2: LLM 结构化摘要 ──────────────────────────────────
        if provider is None or time.time() < _summary_cooldown_until:
            cooldown_remaining = max(0, _summary_cooldown_until - time.time())
            if cooldown_remaining > 0:
                print(f"[ContextManager] 摘要冷却中，剩余 {cooldown_remaining:.0f}s，执行兜底截断")
            messages = self._fallback_truncate(messages)
            return messages, True

        # 切割：system(前 PROTECT_FIRST_N) + 中间 + 尾部(末尾 PROTECT_LAST_N)
        system_msgs = messages[:PROTECT_FIRST_N]
        body        = messages[PROTECT_FIRST_N:]
        tail        = body[-PROTECT_LAST_N:] if len(body) > PROTECT_LAST_N else body
        middle      = body[:-PROTECT_LAST_N] if len(body) > PROTECT_LAST_N else []

        if not middle:
            # 没有中间段可以摘要，直接兜底截断
            messages = self._fallback_truncate(messages)
            return messages, True

        # 调用 LLM 生成摘要（支持迭代更新）
        summary = _generate_summary(middle, provider, previous_summary=self._previous_summary)

        if summary is None:
            # 摘要失败，兜底截断
            messages = self._fallback_truncate(messages)
            return messages, True

        # 保存摘要供下次迭代更新（对齐 Hermes _previous_summary）
        self._previous_summary = summary

        # 构造摘要消息对（user + assistant ack，避免连续 user 消息）
        summary_msg = {
            "role": "user",
            "content": SUMMARY_PREFIX + summary,
        }
        ack_msg = {
            "role": "assistant",
            "content": "好的，我已了解之前的对话背景，将继续为您服务。",
        }

        compressed = system_msgs + [summary_msg, ack_msg] + tail
        after_l2_chars = estimate_chars(compressed)

        print(
            f"[ContextManager] Layer2 压缩完成: "
            f"{original_len} 条消息 → {len(compressed)} 条，"
            f"{current_chars:,} → {after_l2_chars:,} 字符，"
            f"摘要 {len(summary)} 字符"
        )
        return compressed, True

    def _fallback_truncate(self, messages: list) -> list:
        """
        兜底：当 LLM 摘要不可用时，强制保留 system + 末尾。
        对齐 Hermes compress 末尾的 fallback 逻辑。
        """
        system = messages[:PROTECT_FIRST_N]
        tail   = messages[-PROTECT_LAST_N:]
        result = system + tail
        print(f"[ContextManager] 兜底截断: 保留前 {PROTECT_FIRST_N} + 末尾 {PROTECT_LAST_N} 条")
        return result


# ══════════════════════════════════════════════════════════════════════════════
# IterationBudget
# 完整对齐 Hermes run_agent.py IterationBudget (lines 170-212)
# ══════════════════════════════════════════════════════════════════════════════

class IterationBudget:
    """
    线程安全的迭代次数计数器。
    每次 run_conversation 调用创建一个新实例。
    预算耗尽后有一次 Grace Call 机会供 AI 生成最终总结。
    """

    def __init__(self, max_total: int = MAX_ITERATIONS):
        self.max_total = max_total
        self._used = 0
        self._lock = threading.Lock()

    def consume(self) -> bool:
        """尝试消耗一次迭代。返回 True 表示允许，False 表示预算耗尽。"""
        with self._lock:
            if self._used >= self.max_total:
                return False
            self._used += 1
            return True

    def refund(self) -> None:
        """归还一次迭代（用于工具调用不计入主循环的场景）。"""
        with self._lock:
            if self._used > 0:
                self._used -= 1

    @property
    def used(self) -> int:
        with self._lock:
            return self._used

    @property
    def remaining(self) -> int:
        with self._lock:
            return max(0, self.max_total - self._used)

    def is_exhausted(self) -> bool:
        return self.remaining <= 0


# ══════════════════════════════════════════════════════════════════════════════
# SystemPromptCache
# 对齐 Hermes run_agent.py _cached_system_prompt (lines 1082-1634)
# ══════════════════════════════════════════════════════════════════════════════

class SystemPromptCache:
    """
    每个 session 的系统提示缓存。
    第一次调用 get_or_build 时构建并冻结，之后始终返回同一字符串。
    压缩时调用 invalidate() 强制重建（对齐 Hermes 压缩后 invalidate）。
    """

    def __init__(self):
        self._cached: Optional[str] = None

    def get_or_build(self, builder_fn) -> str:
        """返回缓存的系统提示，若不存在则调用 builder_fn() 构建。"""
        if self._cached is None:
            self._cached = builder_fn()
        return self._cached

    def invalidate(self) -> None:
        """压缩或切换模型后调用，强制下次重建。"""
        self._cached = None

    def is_built(self) -> bool:
        return self._cached is not None


# ══════════════════════════════════════════════════════════════════════════════
# 工具结果大小管理
# 对齐 Hermes tools/tool_result_storage.py
# ══════════════════════════════════════════════════════════════════════════════

def truncate_tool_result(observation: dict, tool_name: str = "") -> dict:
    """
    Layer 1（per-tool）：控制单条工具结果大小。
    对齐 Hermes maybe_persist_tool_result (lines 116-172)。

    Hermes 原版将超大结果写入 /tmp 文件并替换为指针。
    Wenxin 版直接截断（工具结果都是 DB 数据，不需要文件持久化）。
    """
    obs_str = json.dumps(observation, ensure_ascii=False)
    if len(obs_str) <= TOOL_RESULT_MAX_CHARS:
        return observation

    original_size = len(obs_str)

    # 优先截断 results 列表
    if isinstance(observation.get("results"), list) and observation["results"]:
        for keep in range(min(8, len(observation["results"])), 0, -1):
            truncated = dict(observation)
            truncated["results"] = observation["results"][:keep]
            truncated["_truncated"] = True
            truncated["_original_count"] = len(observation["results"])
            truncated["_note"] = f"结果过大 ({original_size} 字符)，仅返回前 {keep} 条"
            if len(json.dumps(truncated, ensure_ascii=False)) <= TOOL_RESULT_MAX_CHARS:
                return truncated

    # 无法结构化截断，粗截字符串
    preview = obs_str[:TOOL_RESULT_MAX_CHARS - 200]
    return {
        "success": observation.get("success", True),
        "_truncated": True,
        "_original_size": original_size,
        "_preview": preview,
        "message": f"[{tool_name}] 结果过大 ({original_size} 字符)，已截断至 {TOOL_RESULT_MAX_CHARS} 字符",
    }


def enforce_turn_budget(tool_messages: list) -> list:
    """
    Layer 3（per-turn aggregate）：控制单次 Turn 所有工具结果的总大小。
    对齐 Hermes enforce_turn_budget (lines 175-226)。

    如果总大小超过 TOOL_RESULT_TURN_BUDGET，从最大的结果开始截断。
    返回处理后的 tool_messages 列表。
    """
    total = sum(len(m.get("content", "")) for m in tool_messages)
    if total <= TOOL_RESULT_TURN_BUDGET:
        return tool_messages

    print(f"[ContextManager] Turn 工具结果总计 {total:,} 字符，超出预算 {TOOL_RESULT_TURN_BUDGET:,}，开始缩减")

    # 找出最大的消息，逐步截断
    result = [dict(m) for m in tool_messages]
    while True:
        total = sum(len(m.get("content", "")) for m in result)
        if total <= TOOL_RESULT_TURN_BUDGET:
            break
        # 找最大的非占位符消息
        largest_idx = max(
            range(len(result)),
            key=lambda i: len(result[i].get("content", ""))
            if result[i].get("content") != PRUNED_TOOL_PLACEHOLDER else 0
        )
        content = result[largest_idx].get("content", "")
        if len(content) <= 200:
            break  # 已经都很小了，无法再压缩
        # 截断到一半
        new_content = content[:len(content) // 2] + f"\n[内容截断，原始大小 {len(content)} 字符]"
        result[largest_idx]["content"] = new_content

    after = sum(len(m.get("content", "")) for m in result)
    print(f"[ContextManager] Turn 预算缩减后: {after:,} 字符")
    return result
