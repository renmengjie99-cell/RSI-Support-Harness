"""Locust load test for the CoreCoder CS FastAPI /chat endpoint.

Run against a local uvicorn server:
  locust -f scripts/locustfile.py --headless -u 20 -r 20 -t 20s \
    --host http://127.0.0.1:8011 --csv evals/results/public/benchmarks/first_run/locust_demo

Each request uses a fresh customer/session id to avoid semantic/tool cache hits,
so every request exercises the service/LLM path.
"""

from __future__ import annotations

import os
import uuid

from locust import HttpUser, between, task


class CSUser(HttpUser):
    wait_time = between(0.5, 1.5)

    @task
    def chat(self):
        uid = uuid.uuid4().hex[:12]
        message = os.getenv("LOCUST_MESSAGE", "你好，请问在吗？")
        payload = {
            "customer_id": f"locust-{uid}",
            "session_id": f"locust-{uid}",
            "message": message,
        }
        with self.client.post("/chat", json=payload, catch_response=True, name="/chat") as resp:
            if resp.status_code != 200:
                resp.failure(f"status={resp.status_code}")
                return
            try:
                data = resp.json()
            except ValueError:
                resp.failure("invalid_json")
                return
            if not data.get("reply"):
                resp.failure("empty_reply")
