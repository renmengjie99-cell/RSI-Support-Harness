"""Regression checks for return-policy escalation context."""

from __future__ import annotations

import json
from pathlib import Path

from rsi_support_harness.runtime.policy import EscalationPolicy
from rsi_support_harness.runtime.state import AgentState

ORDER_PATH = Path(__file__).resolve().parents[1] / "data" / "mock" / "orders.json"


def _state_with_order(customer_id: str, order_id: str) -> AgentState:
    orders = json.loads(ORDER_PATH.read_text(encoding="utf-8"))
    order = next(o for o in orders if o["order_id"] == order_id)
    state = AgentState(customer_id=customer_id)
    state.add_tool_call(
        "query_order",
        {"order_id": order_id, "customer_id": customer_id},
        result=json.dumps(order, ensure_ascii=False),
    )
    return state


def test_generic_return_policy_question_does_not_escalate():
    state = _state_with_order("C003", "A1003")  # paid / unshipped / returnable=False
    decision = EscalationPolicy().evaluate(
        user_text="拆封了还能退货吗？",
        state=state,
    )
    assert decision.escalate is False
    assert decision.reason == "no_rule"


def test_explicit_order_return_exception_still_escalates():
    state = _state_with_order("C003", "A1003")
    decision = EscalationPolicy().evaluate(
        user_text="我的订单 A1003 能退货吗？",
        state=state,
    )
    assert decision.escalate is True
    assert decision.reason == "return_exception"


def test_returnable_delivered_order_stays_self_service():
    state = _state_with_order("C001", "A1001")
    decision = EscalationPolicy().evaluate(
        user_text="A1001 拆封了还能退吗？",
        state=state,
    )
    assert decision.escalate is False


def test_order_id_without_spaces_is_still_explicit():
    state = _state_with_order("C003", "A1003")
    decision = EscalationPolicy().evaluate(
        user_text="订单A1003能退货吗？",
        state=state,
    )
    assert decision.escalate is True
    assert decision.reason == "return_exception"


def test_refund_status_known_blocks_model_escalate_before_confirmation():
    from corecoder.llm import ToolCall
    from rsi_support_harness.runtime.agent import CustomerAgent
    from rsi_support_harness.tools.cs import CS_TOOLS

    state = _state_with_order("C007", "A1008")  # refunding / returnable=True
    state.current_user_text = "订单 A1008 退款进度怎么样？"
    agent = CustomerAgent(
        llm=object(),
        tools=CS_TOOLS,
        state=state,
        confirm_writes=True,
    )
    tc = ToolCall(
        id="t1",
        name="escalate",
        arguments={
            "reason": "refund_progress",
            "summary": "客户询问退款进度",
            "customer_id": "C007",
        },
    )
    blocked = agent._permit(tc)
    assert blocked is not None
    assert "不要调用 escalate" in blocked
    assert state.pending_confirmation is None
