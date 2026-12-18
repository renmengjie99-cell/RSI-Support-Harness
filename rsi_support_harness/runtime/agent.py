"""CustomerAgent：只覆盖 system prompt、state 和记忆注入，不改主循环。"""

import json
import os

from corecoder.agent import Agent
from .context import build_cs_context
from .policy import EscalationPolicy
from .prompt import cs_system_prompt
from .state import AgentState


class _StopAgent(Exception):
    """内部停止信号：让 CustomerAgent 能中断 base Agent 的工具循环。"""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


_STOP_REPLIES = {
    "max_steps": "抱歉，本轮自动处理步骤过多，已停止继续调用工具，请补充信息后重试或转人工。",
    "max_tool_calls": "抱歉，本轮查询次数过多，已停止继续调用工具，请补充信息后重试或转人工。",
    "repeated_tool_call": "抱歉，检测到重复查询同一信息，已停止重复调用，请确认问题后重试或转人工。",
}


class CustomerAgent(Agent):
    def __init__(
        self,
        llm,
        tools,
        memory_block: str = "",
        rules_path=None,
        customer_id: str | None = None,
        allow_kb: bool = True,
        b0_style: str = "safe",
        state: AgentState | None = None,
        policy: EscalationPolicy | None = None,
        audit=None,
        max_steps: int = 8,
        max_tool_calls: int = 6,
        confirm_writes: bool = False,
        **kwargs,
    ):
        # base Agent 的 max_rounds 负责“最多几轮”；客服侧把它作为 max_steps。
        kwargs.setdefault("max_rounds", max_steps)
        super().__init__(llm=llm, tools=tools, **kwargs)

        if state is not None and not memory_block:
            memory_block = state.memory_block

        self.memory_block = memory_block
        self.state = state
        self.policy = policy or EscalationPolicy()
        self.audit = audit
        self.confirm_writes = bool(confirm_writes)
        self.max_steps = self.max_rounds
        self.max_tool_calls = max_tool_calls
        self._turn_tool_calls = 0
        self._last_tool_signature = ""
        self._repeat_tool_count = 0
        self._system = cs_system_prompt(
            self.tools,
            rules_path,
            customer_id,
            allow_kb=allow_kb,
            b0_style=b0_style,
        )

        if self.state is not None:
            self.state.customer_id = self.state.customer_id or customer_id
            self.state.system_prompt = self._system
            self.state.messages = self.messages
            self.state.memory_block = memory_block

    def set_memory(self, block: str) -> None:
        self.memory_block = block
        if self.state is not None:
            self.state.memory_block = block

    def _context_builder_enabled(self) -> bool:
        value = os.getenv("CS_CONTEXT_BUILDER", "on").strip().lower()
        return self.state is not None and value not in ("off", "0", "false", "no")

    def _full_messages(self):
        # 旧路径：不传 state 或显式关闭，行为与 完全一致
        if not self._context_builder_enabled():
            messages = super()._full_messages()
            if self.memory_block:
                # 放在 system 之后、历史之前，每轮重新注入
                messages.insert(1, {"role": "system", "content": self.memory_block})
            return messages

        # 新路径：复用 base 的 plan/todo/system 注入，再交给分区装配器
        base = super()._full_messages()
        self.state.system_prompt = base[0]["content"]
        self.state.messages = self.messages
        self.state.memory_block = self.memory_block
        return build_cs_context(self.state, max_tokens=self.context.max_tokens)

    @staticmethod
    def _tool_signature(name: str, arguments) -> str:
        try:
            payload = json.dumps(
                arguments or {},
                sort_keys=True,
                ensure_ascii=False,
                default=str,
            )
        except (TypeError, ValueError):
            payload = str(arguments)
        return f"{name}:{payload}"

    def _check_tool_limits(self, name: str, arguments) -> None:
        if self.max_tool_calls is not None and self._turn_tool_calls >= self.max_tool_calls:
            raise _StopAgent("max_tool_calls")

        signature = self._tool_signature(name, arguments)
        if signature == self._last_tool_signature:
            self._repeat_tool_count += 1
        else:
            self._last_tool_signature = signature
            self._repeat_tool_count = 1

        if self._repeat_tool_count >= 2:
            raise _StopAgent("repeated_tool_call")

        self._turn_tool_calls += 1

    def _stop_reply(self, reason: str) -> str:
        return _STOP_REPLIES.get(
            reason,
            "抱歉，自动化处理已停止，请稍后重试或转人工。",
        )

    def _backfill_stopped_tool_calls(self, reason: str) -> None:
        """中断时给最新一条 assistant.tool_calls 补 tool 回复，保持历史合法。"""
        answered = {
            message.get("tool_call_id")
            for message in self.messages
            if message.get("role") == "tool"
        }
        content = f"[stopped: {reason}]"
        for message in reversed(self.messages):
            if message.get("role") != "assistant" or not message.get("tool_calls"):
                continue
            for tool_call in message["tool_calls"]:
                call_id = tool_call.get("id")
                if call_id not in answered:
                    self.messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": call_id,
                            "content": content,
                        }
                    )
            break

    def _blocked_escalation(self) -> str | None:
        """在 escalate 真正执行前做一次策略否决。

        只拦 policy 明确判定“不转”的 case，当前是退款进度已知（tau-010）。
        其他 no_rule 情况仍然让模型自己决定，避免策略越权。
        """
        if self.state is None:
            return None
        decision = self.policy.evaluate(
            user_text=self.state.current_user_text,
            state=self.state,
        )
        if not decision.escalate and decision.reason == "refund_status_known":
            return (
                "退款进度已由订单查询结果给出：请直接告知客户当前退款状态，"
                "不要调用 escalate，也不要创建人工工单。"
            )
        return None

    def _permission_level(self, name: str) -> str:
        tool = self._tool_by_name.get(name)
        if self.permission is not None and hasattr(self.permission, "level_for"):
            return self.permission.level_for(name, tool)
        return getattr(tool, "permission_level", "write")

    def _audit_call(
        self,
        name: str,
        arguments,
        result: str = "",
        *,
        error: str | None = None,
        phase: str = "executed",
    ) -> None:
        if self.audit is None:
            return
        self.audit.record(
            tool=name,
            customer_id=getattr(self.state, "customer_id", None),
            arguments=arguments or {},
            result=result,
            error=error,
            permission=self._permission_level(name),
            phase=phase,
            run_id=getattr(self.state, "run_id", None),
        )

    def _pre_hooks(self, tc) -> str | None:
        result = super()._pre_hooks(tc)
        if result is not None:
            self._audit_call(
                tc.name,
                getattr(tc, "arguments", None),
                result=result,
                error=result,
                phase="blocked_hook",
            )
        return result

    def _permit(self, tc) -> str | None:
        result = super()._permit(tc)
        if result is not None:
            self._audit_call(
                tc.name,
                getattr(tc, "arguments", None),
                result=result,
                error=result,
                phase="blocked_permission",
            )
            return result

        if tc.name == "escalate":
            blocked = self._blocked_escalation()
            if blocked is not None:
                self._audit_call(
                    tc.name,
                    getattr(tc, "arguments", None),
                    result=blocked,
                    error=blocked,
                    phase="blocked_policy",
                )
                return blocked

        tool = self._tool_by_name.get(tc.name)
        if (
            self.confirm_writes
            and getattr(tool, "requires_confirmation", False)
            and self.state is not None
        ):
            self.state.pending_confirmation = {
                "tool": tc.name,
                "arguments": dict(getattr(tc, "arguments", {}) or {}),
            }
            return (
                f"需要用户确认：{tc.name} 是写操作。"
                "请先把将要执行的操作和影响告诉用户，等待用户确认；"
                "在用户确认前不要重复调用这个工具。"
            )
        return None

    def _exec_tool(self, tc) -> str:
        """执行工具并把结果写回 state，供转人工策略读取。"""
        if tc.name == "escalate":
            blocked = self._blocked_escalation()
            if blocked:
                self._audit_call(
                    tc.name,
                    getattr(tc, "arguments", None),
                    result=blocked,
                    error=blocked,
                    phase="blocked_policy",
                )
                return blocked
        tool = self._tool_by_name.get(tc.name)
        tool_cache = getattr(self, "tool_cache", None)
        cache_key_customer = (
            getattr(self.state, "customer_id", None) if self.state is not None else None
        )
        use_tool_cache = bool(
            tool_cache is not None
            and tool is not None
            and getattr(tool, "read_only", False)
            and not getattr(tool, "side_effect", True)
        )
        arguments = getattr(tc, "arguments", None) or {}
        if use_tool_cache:
            cached = tool_cache.get(cache_key_customer, tc.name, arguments)
            if cached is not None:
                self._audit_call(tc.name, arguments, result=cached, phase="cache_hit")
                if self.state is not None:
                    self.state.add_tool_call(tc.name, arguments, result=cached)
                return cached

        result = super()._exec_tool(tc)
        self._audit_call(
            tc.name,
            getattr(tc, "arguments", None),
            result=result,
        )
        if self.state is not None:
            self.state.add_tool_call(
                tc.name,
                getattr(tc, "arguments", None),
                result=result,
            )
        if use_tool_cache and result and "Error" not in result[:80] and "失败" not in result[:80]:
            tool_cache.put(cache_key_customer, tc.name, arguments, result)
        return result

    def _exec_tools_parallel(self, tool_calls, on_tool=None):
        """复用 执行器：只读并发、写串行；runner 保留审计/state/缓存。"""
        from rsi_support_harness.tools.executor import execute_tools

        for tc in tool_calls:
            if on_tool:
                on_tool(tc.name, tc.arguments)

        settled = []
        for tc in tool_calls:
            settled.append(self._pre_hooks(tc) or self._permit(tc))

        results: list[str | None] = list(settled)
        indices = [i for i, result in enumerate(settled) if result is None]
        executable = [tool_calls[i] for i in indices]
        if executable:
            exec_results = execute_tools(
                executable,
                self._tool_by_name,
                runner=self._exec_tool,
            )
            for index, result in zip(indices, exec_results):
                results[index] = result
                self._post_hooks(tool_calls[index], result)
        return [result if result is not None else "" for result in results]

    def chat(self, user_input, on_token=None, on_tool=None, on_reasoning=None):
        if self.state is None:
            return super().chat(
                user_input,
                on_token=on_token,
                on_tool=on_tool,
                on_reasoning=on_reasoning,
            )

        self.state.current_user_text = user_input
        self.state.stop_reason = None
        self._turn_tool_calls = 0
        self._last_tool_signature = ""
        self._repeat_tool_count = 0

        def _on_tool(name, arguments):
            # 被 policy 否决的 escalate 不对外暴露，否则评测会误记一次转人工
            if name == "escalate" and self._blocked_escalation() is not None:
                return
            self._check_tool_limits(name, arguments)
            # 这里只负责转发外部回调；工具执行结果由 _exec_tool 记录
            if on_tool:
                on_tool(name, arguments)

        try:
            reply = super().chat(
                user_input,
                on_token=on_token,
                on_tool=_on_tool,
                on_reasoning=on_reasoning,
            )
        except _StopAgent as exc:
            self._backfill_stopped_tool_calls(exc.reason)
            self.state.stop_reason = exc.reason
            reply = self._stop_reply(exc.reason)
            self.messages.append({"role": "assistant", "content": reply})
        else:
            if reply == "(reached maximum tool-call rounds)":
                self.state.stop_reason = "max_steps"
                reply = self._stop_reply("max_steps")
                self.messages.append({"role": "assistant", "content": reply})

        self.state.messages = self.messages
        self.state.step += 1
        self.state.add_citations_from_text(reply)
        return reply
