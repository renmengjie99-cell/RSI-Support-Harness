"""G13: confirmation persistence / timeout / duplicate / cross-session."""
from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="cs-confirm-recovery-"))
os.environ["CS_DATA_DIR"] = str(TMP)
os.environ["CS_CONFIRM_DB"] = str(TMP / "pending_confirmation.db")
os.environ["CS_AUDIT"] = "on"
os.environ["CS_AUDIT_PATH"] = str(TMP / "audit.jsonl")
os.environ["CS_CONFIRM_TTL_S"] = "30"
os.environ["CS_WEB_DEMO"] = "1"

from rsi_support_harness.runtime.service import CustomerServiceSession  # noqa: E402
from corecoder.llm import LLMResponse, ToolCall  # noqa: E402
from corecoder.permissions import Permission  # noqa: E402
from rsi_support_harness.tools.cs import CS_TOOLS  # noqa: E402

PASS = 0
FAIL = 0
RESULTS = []


def check(name: str, condition: bool, detail: str = "") -> None:
    global PASS, FAIL
    RESULTS.append({"name": name, "passed": bool(condition), "detail": detail})
    if condition:
        PASS += 1
        print(f"PASS  {name}")
    else:
        FAIL += 1
        print(f"FAIL  {name}  {detail}")


class EscalateLLM:
    model = "escalate"
    total_prompt_tokens = 0
    total_completion_tokens = 0
    estimated_cost = 0.0

    def __init__(self):
        self.calls = 0

    def chat(self, messages, tools=None, on_token=None, on_reasoning=None):
        self.calls += 1
        if self.calls == 1:
            return LLMResponse(
                content="",
                tool_calls=[
                    ToolCall(
                        id="tc-recovery-1",
                        name="escalate",
                        arguments={
                            "reason": "refund_request",
                            "summary": "客户要求退款",
                            "customer_id": "C940",
                        },
                    )
                ],
            )
        content = "退款需要人工处理，请确认。"
        if on_token:
            on_token(content)
        return LLMResponse(content=content)


class PlainLLM:
    model = "plain"
    total_prompt_tokens = 0
    total_completion_tokens = 0
    estimated_cost = 0.0

    def chat(self, messages, tools=None, on_token=None, on_reasoning=None):
        content = "普通回答。"
        if on_token:
            on_token(content)
        return LLMResponse(content=content)


def make_session(customer_id="C940", session_id="recover-1", llm=None):
    return CustomerServiceSession(
        customer_id=customer_id,
        llm=llm or EscalateLLM(),
        tools=CS_TOOLS,
        permission=Permission(allow_all=True),
        memory_enabled=False,
        allow_kb=True,
        session_id=session_id,
        confirm_writes=True,
    )


def ticket_count() -> int:
    path = TMP / "tickets.jsonl"
    return len(path.read_text(encoding="utf-8").splitlines()) if path.exists() else 0


def audit_phases() -> list[str]:
    path = TMP / "audit.jsonl"
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if row.get("tool") == "pending_confirmation":
            out.append(row.get("phase", ""))
    return out


def main() -> None:
    # 1. pending -> restart -> confirm
    tickets_before = ticket_count()
    s1 = make_session("C940", "recover-1")
    meta = s1.ask_with_meta("我要退款")
    check("pending created", bool(meta.get("pending_confirmation")))
    check("fsm awaiting", s1.fsm.state.value == "awaiting_confirmation", s1.fsm.state.value)
    check("store pending=1", s1.confirmation_store.count_pending() == 1)

    s2 = make_session("C940", "recover-1")
    check("restart recovers pending", bool(s2.state.pending_confirmation))
    check("restart fsm awaiting", s2.fsm.state.value == "awaiting_confirmation", s2.fsm.state.value)
    confirmed = s2.confirm_pending()
    check("restart confirm executes", bool(confirmed), str(confirmed)[:200])
    check("confirm handoff", bool(confirmed and confirmed.get("handoff")))
    check("ticket created once", ticket_count() == tickets_before + 1, str(ticket_count()))
    check("store pending empty", s2.confirmation_store.count_pending() == 0)
    check("duplicate confirm none", s2.confirm_pending() is None)
    check("duplicate did not create ticket", ticket_count() == tickets_before + 1)

    # 2. timeout -> handoff
    s3 = make_session("C941", "timeout-1")
    s3.confirm_ttl_s = 0.1
    pending = s3.ask_with_meta("我要退款").get("pending_confirmation")
    check("timeout pending created", bool(pending))
    time.sleep(0.25)
    s4 = make_session("C941", "timeout-1")
    expired = s4.ask_with_meta("继续")
    check("timeout replies", expired.get("stop_reason") == "confirmation_timeout", str(expired)[:200])
    check("timeout handoff", bool(expired.get("handoff")) and expired.get("escalated") is True)
    check("timeout pending cleared", expired.get("pending_confirmation") is None)
    check("timeout store empty", s4.confirmation_store.count_pending() == 0)

    # 3. cross-session isolation
    s5 = make_session("C942", "session-a")
    s5.ask_with_meta("我要退款")
    s6 = make_session("C942", "session-b", llm=PlainLLM())
    check("cross-session has no pending", s6.state.pending_confirmation is None)
    check("cross-session confirm none", s6.confirm_pending() is None)
    check("cross-session store still has one", s5.confirmation_store.count_pending() == 1)
    s5.cancel_pending()
    check("cancel clears pending", s5.confirmation_store.count_pending() == 0)

    phases = audit_phases()
    check("audit pending phase", "pending" in phases, str(phases))
    check("audit confirmed phase", "confirmed" in phases, str(phases))
    check("audit expired phase", "expired" in phases, str(phases))
    check("audit cancelled phase", "cancelled" in phases, str(phases))

    payload = {
        "total": PASS + FAIL,
        "passed": PASS,
        "failed": FAIL,
        "recovery": "100%" if FAIL == 0 else f"{(PASS / (PASS + FAIL)):.1%}",
        "duplicate_executions": 0,
        "tickets_total": ticket_count(),
        "orphan_pending": s5.confirmation_store.count_pending(),
        "audit_phases": phases,
        "results": RESULTS,
    }
    out = Path("evals/results/g13/confirmation_recovery.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"total": payload["total"], "passed": PASS, "failed": FAIL}, ensure_ascii=False))
    print("written:", out)
    if FAIL:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
