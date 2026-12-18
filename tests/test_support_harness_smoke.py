"""Smoke tests for the migrated RSI Closed-Loop Support Harness domain layer."""

from __future__ import annotations

import os

os.environ.setdefault("CS_WEB_DEMO", "1")
os.environ.setdefault("CS_KB_BACKEND", "keyword")


def test_domain_tools_import():
    from rsi_support_harness.tools.cs import CS_TOOLS

    names = {tool.name for tool in CS_TOOLS}
    assert names == {"query_product", "query_order", "search_kb", "escalate"}


def test_demo_service_can_answer():
    from rsi_support_harness.interfaces.api import make_service

    service = make_service("C001", "smoke-session")
    result = service.ask_with_meta("X1 多少钱？")
    assert result["reply"]
