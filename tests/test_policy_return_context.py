"""Regression checks for return-policy escalation context."""

from __future__ import annotations

import json
from pathlib import Path

from supportloop.runtime.policy import EscalationPolicy
from supportloop.runtime.state import AgentState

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
