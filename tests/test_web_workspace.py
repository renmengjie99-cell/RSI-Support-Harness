"""Offline checks for the local workspace using real RSI Closed-Loop Support Harness tools."""

import json
import os
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from corecoder.llm import LLM, LLMResponse
from web.backend import live_agent, workspace


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.tickets = root / "tickets.jsonl"
        stack.enter_context(patch.dict(os.environ, CS_CONFIRM_DB=str(root / "pending.db")))
        stack.enter_context(patch("rsi_support_harness.tools.escalate.DATA_DIR", root))
        stack.enter_context(patch.object(live_agent, "ROOT", root / "web"))
        # Simulate a model that skips the required tool and invents a citation.
        stack.enter_context(patch.object(LLM, "chat", side_effect=lambda *a, **kw: LLMResponse(content="答复 [KB#fake-0]")))
        self.client = stack.enter_context(TestClient(workspace.app))
        session = self.client.post("/api/sessions", json={"customer_id": "C001"}).json()
        self.identity = {"customer_id": "C001", "session_id": session["id"]}
        self.session = workspace.get(session["id"])
        stack.callback(self.close_session)

    def close_session(self):
        workspace.sessions.pop(self.session.id)
        if self.session.srv:
            self.session.srv.confirmation_store.conn.close()
            self.session.srv.agent.llm.client.close()

    def test_sse_tools_and_evidence(self):
        for version, (question, tool) in enumerate([("查订单 A1001", "query_order"), ("拆封后能退货吗", "search_kb")]):
            response = self.client.post("/api/chat/stream", json={**self.identity, "version": version, "message": question})
            self.assertIn("event: tool", response.text)
            self.assertTrue(response.text.endswith("data: [DONE]\n\n"))
            event = response.text.split("event: meta\ndata: ")[1].splitlines()[0]
            reply = json.loads(event)["messages"][-1]
            self.assertIn(tool, reply["tools"])
            self.assertNotIn("fake", reply["text"])
            if version == 0:
                self.assertEqual(reply["order"], "A1001")
            else:
                self.assertEqual(reply["code"], "KB#return-policy-0")

    def test_policy_escalation_requires_confirmation(self):
        sid = self.session.id
        self.assertEqual(self.client.get(f"/api/sessions/{sid}/orders/A1002").status_code, 404)
        result = self.client.post("/api/chat", json={**self.identity, "message": "查询订单 A1002"}).json()
        self.assertEqual(result["state"], "confirm")
        self.assertNotIn("orderData", result["messages"][-1])
        self.assertFalse(self.tickets.exists())
        self.decide(result, "cancel")
        self.assertFalse(self.tickets.exists())

    def decide(self, state, decision):
        body = {
            **self.identity,
            "version": state["version"],
            "decision": decision,
            "confirmation": state["messages"][-1]["confirmation"],
        }
        response = self.client.post("/api/chat", json=body)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.post("/api/chat", json=body).status_code, 409)
        return response.json()

    def test_refund_requires_confirmation_and_writes_once(self):
        body = {**self.identity, "message": "我想申请订单 A1001 的退款，请帮我处理。"}
        result = self.client.post("/api/chat", json=body).json()
        self.assertEqual(result["state"], "confirm")
        self.assertFalse(self.tickets.exists())
        queued = self.decide(result, "confirm")
        self.assertEqual(queued["state"], "queue")
        ticket = json.loads(self.tickets.read_text(encoding="utf-8"))
        self.assertEqual(ticket["ticket_id"], queued["packet"]["ticket_id"])
