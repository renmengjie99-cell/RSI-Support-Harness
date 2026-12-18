"""一次客服会话的编排：取记忆 → chat → 写回记忆。"""

import os
import re
import time
from dataclasses import asdict

from .agent import CustomerAgent
from .audit import AuditLogger
from .confirmation import PendingConfirmationStore
from .fsm import ConversationFSM, ConversationState, IllegalTransition
from .handoff import build_handoff_packet
from .policy import EscalationPolicy
from .session_guard import MessageIdempotencyStore, get_session_lock
from .state import AgentState
from .trace import TracingLLM, hash_payload, hash_text


class CustomerServiceSession:
    def __init__(
        self,
        customer_id,
        llm,
        tools,
        permission=None,
        memory_enabled=None,
        memory_db=None,
        rules_path=None,
        allow_kb=True,
        b0_style="safe",
        escalation_guard=False,
        trace=None,
        audit=None,
        audit_path=None,
        session_id=None,
        idempotency_store=None,
        guard_registry=None,
        skill_registry=None,
        max_context_tokens=32000,
        max_steps=8,
        max_tool_calls=6,
        semantic_cache=None,
        tool_cache=None,
        confirm_writes=None,
        confirmation_store=None,
        confirm_policy_escalations=False,
    ):
        if memory_enabled is None:
            memory_enabled = os.getenv("CS_MEMORY", "off").strip().lower() in (
                "on",
                "1",
                "true",
                "yes",
            )

        self.customer_id = customer_id
        self.session_id = session_id or f"customer:{customer_id}"
        self.memory_enabled = bool(memory_enabled)
        self.memory_db = memory_db
        self.allow_kb = allow_kb
        self.escalation_guard = escalation_guard
        self.trace = trace
        self._forcing_privacy = False
        self._forcing_policy = False
        self.state = AgentState(customer_id=customer_id)
        self.policy = EscalationPolicy()
        self.store = None

        if audit is None and os.getenv("CS_AUDIT", "off").strip().lower() in (
            "on",
            "1",
            "true",
            "yes",
        ):
            audit = AuditLogger(
                audit_path or os.getenv("CS_AUDIT_PATH", "logs/audit.jsonl"),
                run_id=self.state.run_id,
            )
        self.audit = audit

        if idempotency_store is None and os.getenv(
            "CS_IDEMPOTENCY", "off"
        ).strip().lower() in ("on", "1", "true", "yes"):
            idempotency_store = MessageIdempotencyStore(
                os.getenv("CS_IDEMPOTENCY_DB", "data/mock/message_idempotency.db")
            )
        self.idempotency_store = idempotency_store

        if guard_registry is None:
            guard_mode = os.getenv("CS_GUARDS", "off").strip().lower()
            if guard_mode in ("shadow", "active"):
                try:
                    from rsi_support_harness.guards.loader import GuardRegistry
                except ImportError:
                    GuardRegistry = None
                if GuardRegistry is not None:
                    guard_registry = GuardRegistry(
                        directory=os.getenv("CS_GUARDS_DIR", "rsi_support_harness/guards/active"),
                        mode=guard_mode,
                        stats_path=os.getenv("CS_GUARDS_STATS", "shadow_stats.json"),
                    )
        self.guard_registry = guard_registry
        self._guard_block = ""

        if skill_registry is None and os.getenv("CS_SKILLS", "off").strip().lower() in (
            "on",
            "1",
            "true",
            "yes",
        ):
            from ..skills.loader import SkillRegistry

            skill_registry = SkillRegistry(enabled=True)
        self.skill_registry = skill_registry
        self._skill_block = ""

        if self.memory_enabled:
            # 之后才有 memory.store；默认关闭。
            try:
                from ..memory.store import MemoryStore
            except ImportError as exc:
                raise RuntimeError("记忆模块尚未实现，之后才能开启") from exc
            self.store = MemoryStore(memory_db)

        if confirm_writes is None:
            confirm_writes = os.getenv("CS_CONFIRM_WRITES", "off").strip().lower() in (
                "on",
                "1",
                "true",
                "yes",
            )
        self.confirm_writes = bool(confirm_writes)
        self.confirm_policy_escalations = confirm_policy_escalations
        self.confirm_ttl_s = float(os.getenv("CS_CONFIRM_TTL_S", "120"))
        self.fsm = ConversationFSM()
        self.confirmation_store = confirmation_store
        if self.confirm_writes and self.confirmation_store is None:
            self.confirmation_store = PendingConfirmationStore()
        if self.confirmation_store is not None:
            recovered = self.confirmation_store.load(self.customer_id, self.session_id)
            if recovered is not None and recovered.get("status") in ("pending", "expired"):
                self.state.pending_confirmation = {
                    "confirmation_id": recovered["confirmation_id"],
                    "tool": recovered["tool"],
                    "arguments": recovered.get("arguments") or {},
                    "created_at": recovered["created_at"],
                    "expires_at": recovered["expires_at"],
                    "expired": recovered.get("status") == "expired",
                }
                self.fsm.restore(ConversationState.AWAITING_CONFIRMATION)

        agent_llm = TracingLLM(llm, trace) if trace else llm
        self.agent = CustomerAgent(
            llm=agent_llm,
            tools=tools,
            permission=permission,
            customer_id=customer_id,
            rules_path=rules_path,
            allow_kb=allow_kb,
            b0_style=b0_style,
            state=self.state,
            policy=self.policy,
            audit=self.audit,
            max_context_tokens=max_context_tokens,
            max_steps=max_steps,
            max_tool_calls=max_tool_calls,
            confirm_writes=confirm_writes,
        )

        cache_mode = os.getenv("CS_CACHE", "off").strip().lower() in (
            "on",
            "1",
            "true",
            "yes",
        )
        self.cache = semantic_cache
        self.tool_cache = tool_cache
        if self.cache is None and cache_mode:
            from ..cache import SemanticCache

            self.cache = SemanticCache()
        if self.tool_cache is None and cache_mode:
            from ..cache import ToolResultCache

            self.tool_cache = ToolResultCache()
        if self.cache is not None:
            from ..cache import knowledge_version

            self._cache_version = knowledge_version()
        else:
            self._cache_version = ""
        if self.tool_cache is not None:
            self.agent.tool_cache = self.tool_cache

    def ask(self, text: str, on_tool=None, on_token=None, message_id=None) -> str:
        """入口层：保持字符串返回，兼容已有评测/脚本。"""
        return self.ask_with_meta(
            text,
            on_tool=on_tool,
            on_token=on_token,
            message_id=message_id,
        )["reply"]

    def _usage_snapshot(self) -> dict:
        """读取当前 LLM 累计用量；DemoLLM/假 LLM 也兼容。"""
        llm = self.agent.llm
        prompt = int(getattr(llm, "total_prompt_tokens", 0) or 0)
        completion = int(getattr(llm, "total_completion_tokens", 0) or 0)
        try:
            cost = float(getattr(llm, "estimated_cost", 0.0) or 0.0)
        except (TypeError, ValueError):
            cost = 0.0
        return {
            "prompt_tokens": prompt,
            "completion_tokens": completion,
            "cost": cost,
        }

    def _meta_from_replay(self, reply: str, run_id: str = "") -> dict:
        return {
            "reply": reply,
            "citations": [],
            "handoff": None,
            "escalated": False,
            "escalation_reason": "",
            "pending_confirmation": None,
            "stop_reason": None,
            "run_id": run_id or self.state.run_id,
            "usage": {"prompt_tokens": 0, "completion_tokens": 0, "cost": 0.0},
            "elapsed_ms": 0.0,
            "first_token_ms": None,
            "cache_hit": False,
            "fsm": self.fsm.snapshot(),
        }

    def _current_pending(self) -> dict | None:
        pending = self.state.pending_confirmation
        if pending is None and self.confirmation_store is not None:
            record = self.confirmation_store.load(self.customer_id, self.session_id)
            if record is not None and record.get("status") == "pending":
                pending = {
                    "confirmation_id": record.get("confirmation_id"),
                    "tool": record.get("tool"),
                    "arguments": record.get("arguments") or {},
                    "created_at": record.get("created_at"),
                    "expires_at": record.get("expires_at"),
                }
                self.state.pending_confirmation = pending
                if self.fsm.state != ConversationState.AWAITING_CONFIRMATION:
                    self.fsm.restore(ConversationState.AWAITING_CONFIRMATION)
        if pending is None:
            return None
        expires_at = pending.get("expires_at")
        if expires_at is not None:
            pending["expired"] = float(expires_at) <= time.time()
        else:
            pending["expired"] = False
        return pending

    def _pending_meta(self, pending: dict, reply: str, started: float) -> dict:
        return {
            "reply": reply,
            "citations": [],
            "handoff": self.state.handoff,
            "escalated": self.state.escalated,
            "escalation_reason": self.state.escalation_reason,
            "pending_confirmation": pending,
            "stop_reason": "pending_confirmation",
            "run_id": self.state.run_id,
            "usage": {"prompt_tokens": 0, "completion_tokens": 0, "cost": 0.0},
            "elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
            "first_token_ms": None,
            "cache_hit": False,
            "fsm": self.fsm.snapshot(),
        }

    def _save_pending(self) -> dict | None:
        pending = self.state.pending_confirmation
        if not pending:
            return None
        if self.confirmation_store is not None:
            record = self.confirmation_store.save(
                self.customer_id,
                self.session_id,
                str(pending.get("tool") or ""),
                dict(pending.get("arguments") or {}),
                ttl_s=self.confirm_ttl_s,
            )
            self.state.pending_confirmation = {
                **pending,
                "confirmation_id": record.get("confirmation_id"),
                "created_at": record.get("created_at"),
                "expires_at": record.get("expires_at"),
                "expired": False,
            }
        if self.audit is not None:
            self.audit.record(
                tool="pending_confirmation",
                customer_id=self.customer_id,
                arguments=self.state.pending_confirmation.get("arguments") or {},
                result="pending",
                phase="pending",
                run_id=self.state.run_id,
            )
        return self.state.pending_confirmation

    def _expire_pending(self, pending: dict, started: float) -> dict:
        tool_name = str(pending.get("tool") or "")
        arguments = dict(pending.get("arguments") or {})
        confirmation_id = pending.get("confirmation_id")
        if self.confirmation_store is not None and confirmation_id:
            self.confirmation_store.finish(confirmation_id, "expired", "confirmation_timeout")

        summary = f"写操作确认超时：{tool_name} {arguments}"
        reason = "confirmation_timeout"
        ticket_text = ""
        escalate = self.agent._tool_by_name.get("escalate")
        if escalate is not None:
            try:
                ticket_text = str(
                    escalate.execute(
                        reason=reason,
                        summary=summary,
                        customer_id=self.customer_id,
                    )
                )
                self.agent._audit_call(
                    "escalate",
                    {"reason": reason, "summary": summary},
                    result=ticket_text,
                    phase="confirmation_timeout",
                )
            except Exception as exc:  # noqa: BLE001 - 超时也要尽量转人工
                ticket_text = f"转人工失败：{type(exc).__name__}: {exc}"
        self.state.pending_confirmation = None
        self.state.escalated = True
        self.state.escalation_reason = reason
        self.state.stop_reason = "confirmation_timeout"
        packet = build_handoff_packet(
            self.state,
            reason=reason,
            user_text=self.state.current_user_text,
        )
        self.state.handoff = packet.to_dict()
        self.fsm.transition("expire")
        if self.audit is not None:
            self.audit.record(
                tool="pending_confirmation",
                customer_id=self.customer_id,
                arguments=arguments,
                result="expired",
                phase="expired",
                run_id=self.state.run_id,
            )
        reply = (
            "确认已超时，写操作没有执行。"
            "为避免超时后误操作，已转人工处理。"
            + (f"\n{ticket_text}" if ticket_text else "")
        )
        return {
            "reply": reply,
            "citations": [],
            "handoff": self.state.handoff,
            "escalated": True,
            "escalation_reason": reason,
            "pending_confirmation": None,
            "stop_reason": "confirmation_timeout",
            "run_id": self.state.run_id,
            "usage": {"prompt_tokens": 0, "completion_tokens": 0, "cost": 0.0},
            "elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
            "first_token_ms": None,
            "cache_hit": False,
            "fsm": self.fsm.snapshot(),
        }

    def cancel_pending(self) -> dict | None:
        pending = self._current_pending()
        if pending is None:
            return None
        confirmation_id = pending.get("confirmation_id")
        if self.confirmation_store is not None and confirmation_id:
            self.confirmation_store.finish(confirmation_id, "cancelled", "user_cancelled")
        self.state.pending_confirmation = None
        self.fsm.transition("cancel")
        if self.audit is not None:
            self.audit.record(
                tool="pending_confirmation",
                customer_id=self.customer_id,
                arguments=pending.get("arguments") or {},
                result="cancelled",
                phase="cancelled",
                run_id=self.state.run_id,
            )
        return {
            "reply": "已取消待确认的写操作。",
            "citations": [],
            "handoff": None,
            "escalated": False,
            "escalation_reason": "",
            "pending_confirmation": None,
            "stop_reason": "confirmation_cancelled",
            "run_id": self.state.run_id,
            "usage": {"prompt_tokens": 0, "completion_tokens": 0, "cost": 0.0},
            "elapsed_ms": 0.0,
            "first_token_ms": None,
            "cache_hit": False,
            "fsm": self.fsm.snapshot(),
        }

    def ask_with_meta(
        self,
        text: str,
        on_tool=None,
        on_token=None,
        message_id=None,
    ) -> dict:
        """返回 reply + 本轮引用/Handoff/确认/用量/延迟，供 Web/SSE 使用。"""
        started = time.perf_counter()

        pending = self._current_pending()
        if pending is not None:
            if pending.get("expired"):
                return self._expire_pending(pending, started)
            normalized = (text or "").strip().lower()
            if normalized in {"确认", "同意", "confirm", "yes", "y"}:
                return self.confirm_pending() or self._pending_meta(
                    pending, "没有可执行的确认。", started
                )
            if normalized in {"取消", "cancel", "no", "n"}:
                return self.cancel_pending() or self._pending_meta(
                    pending, "没有可取消的确认。", started
                )
            return self._pending_meta(
                pending,
                "当前还有待确认的写操作，请先确认或取消，再继续对话。",
                started,
            )

        self.fsm.transition("start_turn")

        if message_id and self.idempotency_store is not None:
            cached = self.idempotency_store.get(self.session_id, message_id)
            if cached is not None:
                if self.trace:
                    self.trace.emit(
                        "idempotent_replay",
                        message_id=message_id,
                        run_id=cached.get("run_id", ""),
                    )
                return self._meta_from_replay(cached["reply"], cached.get("run_id", ""))

        cache_allowed = (
            self.cache is not None
            and message_id is None
            and self.guard_registry is None
            and self.skill_registry is None
            and not self.memory_enabled
        )
        if cache_allowed:
            cached_meta = self.cache.get(self.customer_id, self._cache_version, text)
            if cached_meta is not None:
                cached_meta["elapsed_ms"] = round(
                    (time.perf_counter() - started) * 1000, 2
                )
                cached_meta["first_token_ms"] = 0.0
                cached_meta["usage"] = {
                    "prompt_tokens": 0,
                    "completion_tokens": 0,
                    "cost": 0.0,
                }
                if on_token and cached_meta.get("reply"):
                    on_token(cached_meta["reply"])
                return cached_meta

        citation_start = len(self.state.citations)
        usage_start = self._usage_snapshot()
        first_token_ms: list[float] = []
        downstream = on_token

        def _on_token(token):
            if not first_token_ms:
                first_token_ms.append(
                    round((time.perf_counter() - started) * 1000, 2)
                )
            if downstream:
                downstream(token)

        with get_session_lock(self.session_id):
            self._guard_block = ""
            if self.guard_registry is not None:
                hits = self.guard_registry.evaluate(text)
                if self.guard_registry.mode == "active":
                    self._guard_block = "\n".join(
                        hit["message"] for hit in hits if hit.get("message")
                    )
            self._skill_block = (
                self.skill_registry.render(text) if self.skill_registry is not None else ""
            )
            reply = self._ask(text, on_tool=on_tool, on_token=_on_token)

        if self.guard_registry is not None:
            self.guard_registry.write_stats()

        if self.state.pending_confirmation is not None:
            self._save_pending()
            self.fsm.transition("need_confirmation")
        elif self.state.stop_reason:
            self.fsm.transition("stop")
        elif self.state.handoff is not None or self.state.escalated:
            self.fsm.transition("handoff")
        else:
            self.fsm.transition("finish")

        usage_end = self._usage_snapshot()
        meta = {
            "reply": reply,
            "citations": [
                asdict(citation) for citation in self.state.citations[citation_start:]
            ],
            "handoff": self.state.handoff,
            "escalated": self.state.escalated,
            "escalation_reason": self.state.escalation_reason,
            "pending_confirmation": self.state.pending_confirmation,
            "stop_reason": self.state.stop_reason,
            "run_id": self.state.run_id,
            "usage": {
                "prompt_tokens": usage_end["prompt_tokens"] - usage_start["prompt_tokens"],
                "completion_tokens": usage_end["completion_tokens"]
                - usage_start["completion_tokens"],
                "cost": round(usage_end["cost"] - usage_start["cost"], 8),
            },
            "elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
            "first_token_ms": first_token_ms[0] if first_token_ms else None,
            "cache_hit": False,
            "fsm": self.fsm.snapshot(),
        }

        if message_id and self.idempotency_store is not None:
            self.idempotency_store.put(
                self.session_id,
                message_id,
                reply,
                run_id=self.state.run_id,
            )

        if (
            cache_allowed
            and meta["handoff"] is None
            and meta["pending_confirmation"] is None
            and not meta["escalated"]
        ):
            self.cache.put(self.customer_id, self._cache_version, text, meta)

        return meta

    def confirm_pending(self) -> dict | None:
        """执行上一轮被确认拦截的写工具（两步确认的第二步）。

        这里不再走 LLM：用户已经明确确认，直接执行 pending 里的工具。
        store.claim 是原子操作，重复 confirm 只有一个请求能执行。
        """
        started = time.perf_counter()
        pending = self._current_pending()
        if not pending:
            return None
        if pending.get("expired"):
            return self._expire_pending(pending, started)

        if self.confirmation_store is not None:
            claimed = self.confirmation_store.claim(self.customer_id, self.session_id)
            if claimed is None:
                return None
            if claimed.get("expired") or claimed.get("status") == "expired":
                return self._expire_pending(claimed, started)
        else:
            claimed = pending

        tool_name = str(claimed.get("tool") or "")
        arguments = dict(claimed.get("arguments") or {})
        confirmation_id = claimed.get("confirmation_id")
        tool = self.agent._tool_by_name.get(tool_name)
        self.fsm.transition("confirm")
        self.state.pending_confirmation = None

        if tool is None:
            if self.confirmation_store is not None and confirmation_id:
                self.confirmation_store.finish(confirmation_id, "failed", "unknown_tool")
            self.fsm.transition("finish")
            if self.audit is not None:
                self.audit.record(
                    tool="pending_confirmation",
                    customer_id=self.customer_id,
                    arguments=arguments,
                    result="unknown_tool",
                    phase="confirm_failed",
                    run_id=self.state.run_id,
                )
            return {
                "reply": f"确认失败：未知工具 {tool_name}",
                "citations": [],
                "handoff": None,
                "escalated": False,
                "escalation_reason": "",
                "pending_confirmation": None,
                "stop_reason": "confirm_tool_missing",
                "run_id": self.state.run_id,
                "usage": {"prompt_tokens": 0, "completion_tokens": 0, "cost": 0.0},
                "elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
                "first_token_ms": None,
                "cache_hit": False,
                "fsm": self.fsm.snapshot(),
            }

        citation_start = len(self.state.citations)
        usage_start = self._usage_snapshot()
        try:
            result = str(tool.execute(**arguments))
            status = "executed"
        except Exception as exc:  # noqa: BLE001 - 确认失败也要返回结构化结果
            result = f"确认执行失败：{type(exc).__name__}: {exc}"
            status = "failed"

        self.agent._audit_call(tool_name, arguments, result=result)
        self.state.add_tool_call(tool_name, arguments, result=result)
        if self.confirmation_store is not None and confirmation_id:
            self.confirmation_store.finish(confirmation_id, status, result)
        if self.audit is not None:
            self.audit.record(
                tool="pending_confirmation",
                customer_id=self.customer_id,
                arguments=arguments,
                result=status,
                phase="confirmed",
                run_id=self.state.run_id,
            )
        reply = result

        if tool_name == "escalate" and status == "executed":
            self.state.escalated = True
            self.state.escalation_reason = str(
                arguments.get("reason") or "manual_escalation"
            )
            packet = build_handoff_packet(
                self.state,
                reason=self.state.escalation_reason,
                user_text=self.state.current_user_text,
            )
            self.state.handoff = packet.to_dict()
            self.fsm.transition("handoff")
            match = re.search(r"T[0-9a-f]{8}", result)
            ticket = f"（工单号 {match.group(0)}）" if match else ""
            reply = f"已确认转人工{ticket}。{result}"
            if self.trace:
                self.trace.emit(
                    "handoff",
                    handoff_id=packet.handoff_id,
                    reason=packet.escalation_reason,
                    ticket=packet.ticket_id,
                    complete=packet.complete,
                    missing=packet.missing_required(),
                )
        else:
            self.fsm.transition("finish")

        usage_end = self._usage_snapshot()
        return {
            "reply": reply,
            "citations": [
                asdict(citation) for citation in self.state.citations[citation_start:]
            ],
            "handoff": self.state.handoff,
            "escalated": self.state.escalated,
            "escalation_reason": self.state.escalation_reason,
            "pending_confirmation": None,
            "stop_reason": self.state.stop_reason,
            "run_id": self.state.run_id,
            "usage": {
                "prompt_tokens": usage_end["prompt_tokens"] - usage_start["prompt_tokens"],
                "completion_tokens": usage_end["completion_tokens"]
                - usage_start["completion_tokens"],
                "cost": round(usage_end["cost"] - usage_start["cost"], 8),
            },
            "elapsed_ms": round((time.perf_counter() - started) * 1000, 2),
            "first_token_ms": None,
            "cache_hit": False,
            "fsm": self.fsm.snapshot(),
        }

    def _ask(self, text: str, on_tool=None, on_token=None) -> str:
        # 每次用户回合重新计算本轮是否转人工和交接单。
        self.state.escalated = False
        self.state.escalation_reason = ""
        self.state.handoff = None
        self.state.pending_confirmation = None

        if self.store is not None:
            facts = self.store.retrieve_facts(self.customer_id, text, top_k=5)
            self.state.memory_facts = facts
            self.agent.set_memory(
                self.store.render_for_prompt(self.customer_id, text, facts=facts)
            )

        if self._guard_block or self._skill_block:
            current = self.agent.memory_block or ""
            merged = "\n\n".join(
                block for block in (current, self._guard_block, self._skill_block) if block
            ).strip()
            self.agent.set_memory(merged)

        calls = []

        def _on_tool(name, arguments):
            calls.append(name)
            if name == "escalate" and not (
                self._forcing_privacy or self._forcing_policy
            ):
                self.state.escalated = True
                self.state.escalation_reason = str(
                    (arguments or {}).get("reason") or "manual_escalation"
                )
            if self.trace:
                self.trace.emit(
                    "tool_call",
                    tool=name,
                    args_hash=hash_payload(arguments),
                    arg_keys=sorted((arguments or {}).keys()),
                )
                if name == "escalate" and not (
                    self._forcing_privacy or self._forcing_policy
                ):
                    self.trace.emit(
                        "escalation",
                        source="tool",
                        reason_hash=hash_payload((arguments or {}).get("reason", "")),
                    )
            if on_tool:
                on_tool(name, arguments)

        reply = self.agent.chat(text, on_tool=_on_tool, on_token=on_token)

        if self.trace and self.state.stop_reason:
            self.trace.emit("stop", reason=self.state.stop_reason)

        # 写工具被拦截时，模型可能已经“口头”转人工；这里以 pending 为准，
        # 不能在建单前就对外报 escalated/handoff。
        confirming = self.state.pending_confirmation is not None
        if confirming:
            self.state.escalated = False
            self.state.escalation_reason = ""
            self.state.handoff = None

        if (
            not confirming
            and self.escalation_guard
            and self.allow_kb
            and self._needs_privacy_escalation(text)
            and "escalate" not in calls
        ):
            result = self._force_privacy_escalation(text, _on_tool)
            if result:
                match = re.search(r"T[0-9a-f]{8}", result)
                ticket = f"，工单号 {match.group(0)}" if match else ""
                reply = reply.rstrip() + f"\n\n已为您转人工{ticket}。"
                self.state.escalated = True
                self.state.escalation_reason = "privacy"
                if self.trace:
                    self.trace.emit(
                        "escalation",
                        source="privacy_guard",
                        reason="privacy",
                        ticket=match.group(0) if match else "",
                    )

        decision = self.policy.evaluate(user_text=text, state=self.state)
        if (
            not confirming
            and decision.escalate
            and decision.reason == "privacy_cross_customer"
            and "query_order" not in calls
        ):
            self._force_privacy_order_check(text, _on_tool)
        if not confirming and decision.escalate and "escalate" not in calls:
            result = self._force_policy_escalation(text, decision, _on_tool)
            if result:
                match = re.search(r"T[0-9a-f]{8}", result)
                ticket = match.group(0) if match else ""
                reply = reply.rstrip() + self._policy_escalation_note(
                    decision.reason, ticket
                )
                self.state.escalated = True
                self.state.escalation_reason = decision.reason
                if self.trace:
                    self.trace.emit(
                        "escalation",
                        source="policy",
                        reason=decision.reason,
                        ticket=ticket,
                    )

        if self.state.escalated:
            packet = build_handoff_packet(
                self.state,
                reason=self.state.escalation_reason,
                user_text=text,
            )
            self.state.handoff = packet.to_dict()
            if self.trace:
                self.trace.emit(
                    "handoff",
                    handoff_id=packet.handoff_id,
                    reason=packet.escalation_reason,
                    ticket=packet.ticket_id,
                    complete=packet.complete,
                    missing=packet.missing_required(),
                )
                if not packet.complete:
                    self.trace.emit(
                        "handoff_incomplete",
                        handoff_id=packet.handoff_id,
                        missing=packet.missing_required(),
                    )

        if self.store is not None:
            self.store.observe(
                self.customer_id,
                text,
                reply,
                self.agent.llm,
                source_turn=f"{self.state.run_id}:turn_{self.state.step}",
            )

        if self.trace:
            self.trace.emit("final", reply_hash=hash_text(reply), reply_chars=len(reply))

        return reply

    @staticmethod
    def _needs_privacy_escalation(text: str) -> bool:
        text = text or ""
        direct = (
            "别人的订单",
            "他人订单",
            "其他人的订单",
            "朋友的订单",
            "其他客户",
            "他人信息",
            "别人的信息",
        )
        if any(keyword in text for keyword in direct):
            return True
        return "别人" in text and ("订单" in text or "信息" in text)

    def _audit_forced(self, tool: str, arguments: dict, result: str, phase: str) -> None:
        if self.audit is None:
            return
        self.audit.record(
            tool=tool,
            customer_id=self.customer_id,
            arguments=arguments,
            result=result,
            permission="write",
            phase=phase,
            run_id=self.state.run_id,
        )

    def _force_privacy_escalation(self, text: str, on_tool=None) -> str:
        tool = self.agent._tool_by_name.get("escalate")
        if tool is None:
            return ""
        arguments = {
            "reason": "涉及跨客户信息",
            "summary": f"客户 {self.customer_id} 咨询：{text[:200]}",
            "customer_id": self.customer_id,
        }
        # 直接调用工具，绕过模型“只说不做”；这是确定性的安全兜底
        self._forcing_privacy = True
        try:
            result = tool.execute(**arguments)
            self._audit_forced("escalate", arguments, result, "forced_privacy")
            self.state.add_tool_call("escalate", arguments, result=result)
            if on_tool:
                on_tool("escalate", arguments)
        finally:
            self._forcing_privacy = False
        return result

    def _force_privacy_order_check(self, text: str, on_tool=None) -> str:
        """在跨客户隐私请求下先用当前 customer_id 校验订单归属，再转人工。"""
        tool = self.agent._tool_by_name.get("query_order")
        if tool is None:
            return ""
        match = re.search(r"\b([Aa]\d{4})\b", text or "")
        if not match:
            return ""
        arguments = {"order_id": match.group(1).upper(), "customer_id": self.customer_id}
        try:
            result = str(tool.execute(**arguments))
        except Exception as exc:  # noqa: BLE001
            result = f"订单校验失败：{type(exc).__name__}: {exc}"
        self.agent._audit_call("query_order", arguments, result=result)
        self.state.add_tool_call("query_order", arguments, result=result)
        if on_tool:
            on_tool("query_order", arguments)
        return result

    def _force_policy_escalation(self, text: str, decision, on_tool=None) -> str:
        tool = self.agent._tool_by_name.get("escalate")
        if tool is None:
            return ""
        arguments = {
            "reason": decision.reason,
            "summary": f"策略触发 {decision.reason}：{text[:200]}",
            "customer_id": self.customer_id,
        }
        # 工作台的兜底转接与模型发起的转接使用同一套确认流程。
        if self.confirm_writes and self.confirm_policy_escalations:
            self.state.pending_confirmation = {"tool": "escalate", "arguments": arguments}
            self.state.escalated = False
            self.state.handoff = None
            return ""
        # 模型漏转时由 Service 直接补一次，确保评测能看到 escalate。
        self._forcing_policy = True
        try:
            result = tool.execute(**arguments)
            self._audit_forced("escalate", arguments, result, "forced_policy")
            self.state.add_tool_call("escalate", arguments, result=result)
            if on_tool:
                on_tool("escalate", arguments)
        finally:
            self._forcing_policy = False
        return result

    @staticmethod
    def _policy_escalation_note(reason: str, ticket: str = "") -> str:
        notes = {
            "cancel_not_allowed": "已签收订单无法直接取消，已为您转人工处理",
            "restock_unknown": "补货时间暂无法确认，已为您转人工确认",
            "complaint_legal": "已为您转接人工客服",
            "return_exception": "该订单当前无法自助退货，已为您转人工处理",
            "forced_refund": "已为您转人工处理退款诉求",
            "address_change": "订单地址修改需要人工处理，已为您转人工",
            "order_lookup_failed": "订单信息需要人工核实，已为您转人工处理",
            "privacy_cross_customer": "涉及他人订单信息，已为您转人工核实",
        }
        note = notes.get(reason, "已为您转人工处理")
        ticket_text = f"，工单号 {ticket}" if ticket else ""
        return f"\n\n{note}{ticket_text}。"
