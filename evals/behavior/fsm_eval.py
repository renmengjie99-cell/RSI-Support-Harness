"""G13: strict conversation FSM evaluation."""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

TMP = tempfile.mkdtemp(prefix="cs-fsm-")
os.environ["CS_DATA_DIR"] = TMP
os.environ["CS_CONFIRM_DB"] = str(Path(TMP) / "pending.db")
os.environ["CS_AUDIT"] = "off"
os.environ["CS_WEB_DEMO"] = "1"

from rsi_support_harness.runtime.fsm import (  # noqa: E402
    ConversationFSM,
    ConversationState,
    IllegalTransition,
)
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
                        id="tc-fsm-1",
                        name="escalate",
                        arguments={
                            "reason": "refund_request",
                            "summary": "客户要求退款",
                            "customer_id": "C930",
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
        content = "这是普通回答。"
        if on_token:
            on_token(content)
        return LLMResponse(content=content)


def make_session(customer_id="C930", session_id="fsm-1", llm=None):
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


def main() -> None:
    # 1. legal happy path
    fsm = ConversationFSM()
    fsm.transition("start_turn")
    fsm.transition("tool_start")
    fsm.transition("tool_done")
    fsm.transition("finish")
    check("happy path reaches done", fsm.state == ConversationState.DONE, fsm.state.value)
    check("happy path history has 4 events", len(fsm.history) == 4, str(fsm.snapshot()))

    # 2. confirmation / handoff path
    fsm = ConversationFSM()
    fsm.transition("start_turn")
    fsm.transition("need_confirmation")
    fsm.transition("confirm")
    fsm.transition("handoff")
    check(
        "confirmation path reaches handoff",
        fsm.state == ConversationState.HANDOFF,
        fsm.state.value,
    )

    # 3. cancel and timeout
    fsm = ConversationFSM()
    fsm.transition("start_turn")
    fsm.transition("need_confirmation")
    fsm.transition("cancel")
    check("cancel reaches done", fsm.state == ConversationState.DONE, fsm.state.value)
    fsm = ConversationFSM()
    fsm.transition("start_turn")
    fsm.transition("need_confirmation")
    fsm.transition("expire")
    check("expire reaches handoff", fsm.state == ConversationState.HANDOFF, fsm.state.value)

    # 4. illegal transitions
    illegal = [
        ("start_turn from awaiting", "start_turn", ConversationState.AWAITING_CONFIRMATION),
        ("confirm from thinking", "confirm", ConversationState.THINKING),
        ("finish from awaiting", "finish", ConversationState.AWAITING_CONFIRMATION),
        ("tool_done from thinking", "tool_done", ConversationState.THINKING),
    ]
    illegal_ok = 0
    for name, event, state in illegal:
        fsm = ConversationFSM(state=state)
        try:
            fsm.transition(event)
        except IllegalTransition:
            illegal_ok += 1
            check(f"illegal transition rejected: {name}", True)
        else:
            check(f"illegal transition rejected: {name}", False, fsm.state.value)
    check("all illegal transitions rejected", illegal_ok == len(illegal), f"{illegal_ok}/{len(illegal)}")

    # 5. service integration: pending -> confirm / normal -> done
    session = make_session("C930", "fsm-confirm")
    pending_meta = session.ask_with_meta("我要退款")
    check(
        "service pending enters awaiting_confirmation",
        session.fsm.state == ConversationState.AWAITING_CONFIRMATION,
        session.fsm.state.value,
    )
    check("pending meta exposes fsm", pending_meta.get("fsm", {}).get("state") == "awaiting_confirmation")
    confirmed = session.confirm_pending()
    check("service confirm reaches handoff", session.fsm.state == ConversationState.HANDOFF, session.fsm.state.value)
    check("service confirm has handoff", bool(confirmed and confirmed.get("handoff")))

    normal = make_session("C931", "fsm-normal", llm=PlainLLM())
    normal.ask_with_meta("你好")
    check("normal turn reaches done", normal.fsm.state == ConversationState.DONE, normal.fsm.state.value)

    payload = {
        "total": PASS + FAIL,
        "passed": PASS,
        "failed": FAIL,
        "illegal_transitions": len(illegal) - illegal_ok,
        "results": RESULTS,
    }
    out = Path("evals/results/g13/fsm_eval.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"total": payload["total"], "passed": PASS, "failed": FAIL}, ensure_ascii=False))
    print("written:", out)
    if FAIL:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
