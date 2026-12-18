"""escalate tool."""

import json
import threading
import time
import uuid
from pathlib import Path
from typing import ClassVar

from corecoder.tools.base import Tool
from .common import DATA_DIR


ESCALATE_IDEMPOTENCY_SECONDS = 300.0
_ESCALATE_LOCK = threading.Lock()


class EscalateTool(Tool):
    name = "escalate"
    permission_level = "write"
    requires_confirmation = True
    side_effect = True
    read_only = False
    timeout_s = 10.0
    description = (
        "创建人工工单并转人工。无法确认政策、客户情绪激动、"
        "涉及跨客户信息或信息不足时使用。"
    )
    parameters: ClassVar[dict] = {
        "type": "object",
        "properties": {
            "reason": {"type": "string", "description": "转人工原因"},
            "summary": {"type": "string", "description": "给人工客服的摘要"},
            "customer_id": {"type": "string", "description": "当前客户 ID，可选"},
        },
        "required": ["reason", "summary"],
    }

    def execute(
        self,
        reason: str,
        summary: str,
        customer_id: str | None = None,
    ) -> str:
        path = DATA_DIR / "tickets.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        now = time.time()

        # 同一客户、同一原因、同一摘要的重复调用在短窗口内只建一个工单。
        # 这不是业务去重，而是防止模型/重试把一次转人工写成多张工单。
        with _ESCALATE_LOCK:
            existing = self._find_recent_duplicate(
                path, customer_id, reason, summary, now
            )
            if existing is not None:
                return (
                    f"已存在工单 {existing['ticket_id']}（重复转人工已合并），"
                    "请告知客户人工客服会尽快联系。"
                )

            ticket = {
                "ticket_id": f"T{uuid.uuid4().hex[:8]}",
                "customer_id": customer_id,
                "reason": reason,
                "summary": summary,
                "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                "created_ts": now,
            }
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(ticket, ensure_ascii=False) + "\n")
        return f"已创建工单 {ticket['ticket_id']}，请告知客户人工客服会尽快联系。"

    @staticmethod
    def _find_recent_duplicate(
        path: Path,
        customer_id: str | None,
        reason: str,
        summary: str,
        now: float,
    ) -> dict | None:
        if not path.exists():
            return None
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            return None
        for line in reversed(lines[-200:]):
            try:
                ticket = json.loads(line)
            except (TypeError, ValueError):
                continue
            if (
                ticket.get("customer_id") != customer_id
                or ticket.get("reason") != reason
                or ticket.get("summary") != summary
            ):
                continue
            created = ticket.get("created_ts")
            if created is None:
                try:
                    created = time.mktime(
                        time.strptime(ticket.get("created_at", ""), "%Y-%m-%d %H:%M:%S")
                    )
                except (TypeError, ValueError, OverflowError):
                    continue
            if 0 <= now - float(created) <= ESCALATE_IDEMPOTENCY_SECONDS:
                return ticket
        return None
