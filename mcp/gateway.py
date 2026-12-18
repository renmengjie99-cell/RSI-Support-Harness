"""Post-final: 受治理的 MCP 工具调度器（供 HTTP transport 使用）。

把 stdio server 里“直连 tool.execute”的部分换成可治理的 gateway：
- 权限：CSPermission().level_for() 分 read / write / dangerous；
- 确认：write 工具（escalate）不直接执行，先写 PendingConfirmationStore；
- 审计：AuditLogger 记录每次调用（参数只存 hash）；
- 超时：单工具 timeout_s（可用 MCP_TOOL_TIMEOUT_S 覆盖）。

不修改工具本身，也不改 Agent 主循环；stdio server.py 保持原样。
"""

from __future__ import annotations

import concurrent.futures
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rsi_support_harness.runtime.audit import AuditLogger
from rsi_support_harness.runtime.confirmation import PendingConfirmationStore
from rsi_support_harness.runtime.permission import CSPermission
from rsi_support_harness.tools.cs import CS_TOOLS

PROTOCOL_VERSION = "2025-06-18"
SERVER_VERSION = "0.2"


def _error_payload(code: str, message: str) -> str:
    return json.dumps(
        {"ok": False, "error_code": code, "message": message, "data": None},
        ensure_ascii=False,
    )


class ToolGateway:
    """4 个客服工具的统一入口：权限 → 确认 → 超时执行 → 审计。"""

    def __init__(
        self,
        tools=None,
        permission=None,
        audit_path=None,
        confirm_db=None,
        confirm_ttl_s=None,
        tool_timeout_s=None,
    ):
        self.source_tools = list(tools if tools is not None else CS_TOOLS)
        self.tools = {tool.name: tool for tool in self.source_tools}
        self.permission = permission or CSPermission()
        self.audit = AuditLogger(
            audit_path or os.getenv("MCP_AUDIT_PATH", "logs/mcp_audit.jsonl"),
            run_id="mcp-http",
        )
        self.confirmation_store = PendingConfirmationStore(
            confirm_db
            or os.getenv("MCP_CONFIRM_DB", "data/mock/mcp_pending_confirmation.db")
        )
        if confirm_ttl_s is None:
            confirm_ttl_s = float(os.getenv("MCP_CONFIRM_TTL_S", "120"))
        self.confirm_ttl_s = float(confirm_ttl_s)
        if tool_timeout_s is None:
            raw = os.getenv("MCP_TOOL_TIMEOUT_S", "").strip()
            tool_timeout_s = float(raw) if raw else None
        self.tool_timeout_s = tool_timeout_s

    def list_tools(self):
        return [
            {
                "name": tool.name,
                "description": tool.description,
                "inputSchema": tool.parameters,
            }
            for tool in self.source_tools
        ]

    def _audit(
        self,
        tool,
        customer_id,
        arguments,
        *,
        result="",
        error=None,
        permission="",
        phase="executed",
    ):
        self.audit.record(
            tool=tool or "",
            customer_id=customer_id,
            arguments=arguments or {},
            result=str(result),
            error=error,
            permission=permission,
            phase=phase,
            run_id="mcp-http",
        )

    def _execute(self, name, arguments, customer_id, permission_level, phase="executed"):
        tool = self.tools[name]
        timeout = (
            self.tool_timeout_s
            if self.tool_timeout_s is not None
            else float(getattr(tool, "timeout_s", 30.0))
        )
        pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        future = pool.submit(tool.execute, **arguments)
        try:
            result = str(future.result(timeout=timeout))
        except concurrent.futures.TimeoutError:
            message = f"{name} timed out after {timeout}s"
            self._audit(
                name,
                customer_id,
                arguments,
                result=message,
                error="TOOL_TIMEOUT",
                permission=permission_level,
                phase=phase,
            )
            return _error_payload("TOOL_TIMEOUT", message), True
        except Exception as exc:  # noqa: BLE001
            message = f"tool error: {type(exc).__name__}: {exc}"
            self._audit(
                name,
                customer_id,
                arguments,
                result=message,
                error=type(exc).__name__,
                permission=permission_level,
                phase=phase,
            )
            return message, True
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
        self._audit(
            name,
            customer_id,
            arguments,
            result=result,
            permission=permission_level,
            phase=phase,
        )
        return result, False

    def call(self, name, arguments, customer_id="mcp", session_id="mcp"):
        arguments = dict(arguments or {})
        tool = self.tools.get(name)
        if tool is None:
            text = f"unknown tool: {name}"
            self._audit(
                name, customer_id, arguments,
                result=text, error="unknown_tool", phase="error",
            )
            return {"content": [{"type": "text", "text": text}], "isError": True}

        level = self.permission.level_for(name, tool)
        if level == "dangerous":
            text = f"permission denied: {name} is dangerous"
            self._audit(
                name, customer_id, arguments,
                result=text, error="permission_denied",
                permission=level, phase="blocked_permission",
            )
            return {"content": [{"type": "text", "text": text}], "isError": True}

        if level == "write":
            record = self.confirmation_store.save(
                customer_id, session_id, name, arguments, ttl_s=self.confirm_ttl_s
            )
            payload = {
                "status": "pending_confirmation",
                "tool": name,
                "confirmation_id": record["confirmation_id"],
                "expires_at": record["expires_at"],
                "message": (
                    "写操作需要人工确认，不直接执行；"
                    "请调用 POST /confirm（携带 customer_id / session_id / confirmation_id）。"
                ),
            }
            text = json.dumps(payload, ensure_ascii=False)
            self._audit(
                name, customer_id, arguments,
                result=text, permission=level, phase="pending",
            )
            return {"content": [{"type": "text", "text": text}], "isError": False}

        text, is_error = self._execute(name, arguments, customer_id, level)
        return {"content": [{"type": "text", "text": text}], "isError": is_error}

    def confirm(self, customer_id, session_id, confirmation_id=None):
        record = self.confirmation_store.load(customer_id, session_id)
        if record is None:
            return 404, {"error": "no_pending_confirmation"}
        if confirmation_id and confirmation_id != record.get("confirmation_id"):
            return 409, {"error": "confirmation_mismatch"}
        if record.get("expired") or record.get("status") == "expired":
            self._audit(
                record.get("tool", ""), customer_id, record.get("arguments") or {},
                result="expired", error="confirmation_expired",
                permission="write", phase="expired",
            )
            return 410, {"error": "confirmation_expired", "tool": record.get("tool")}

        claimed = self.confirmation_store.claim(customer_id, session_id)
        if claimed is None:
            return 409, {"error": "confirmation_not_pending"}
        if claimed.get("expired") or claimed.get("status") == "expired":
            self._audit(
                claimed.get("tool", ""), customer_id, claimed.get("arguments") or {},
                result="expired", error="confirmation_expired",
                permission="write", phase="expired",
            )
            return 410, {"error": "confirmation_expired", "tool": claimed.get("tool")}

        tool_name = str(claimed.get("tool") or "")
        arguments = dict(claimed.get("arguments") or {})
        confirmation_id_value = claimed.get("confirmation_id")
        tool = self.tools.get(tool_name)
        if tool is None:
            self.confirmation_store.finish(confirmation_id_value, "failed", "unknown_tool")
            self._audit(
                tool_name, customer_id, arguments,
                result="unknown_tool", error="unknown_tool",
                permission="write", phase="confirm_failed",
            )
            return 200, {
                "status": "failed",
                "error": "unknown_tool",
                "tool": tool_name,
                "confirmation_id": confirmation_id_value,
            }

        text, is_error = self._execute(
            tool_name, arguments, customer_id, "write", phase="confirmed"
        )
        status = "failed" if is_error else "executed"
        self.confirmation_store.finish(confirmation_id_value, status, text)
        return 200, {
            "status": status,
            "tool": tool_name,
            "confirmation_id": confirmation_id_value,
            "reply": text,
        }

    def cancel(self, customer_id, session_id):
        record = self.confirmation_store.load(customer_id, session_id)
        if record is None:
            return 404, {"error": "no_pending_confirmation"}
        if record.get("status") != "pending":
            return 409, {"error": "confirmation_not_pending", "status": record.get("status")}
        self.confirmation_store.cancel(customer_id, session_id)
        self._audit(
            record.get("tool", ""), customer_id, record.get("arguments") or {},
            result="cancelled", permission="write", phase="cancelled",
        )
        return 200, {"status": "cancelled", "tool": record.get("tool")}
