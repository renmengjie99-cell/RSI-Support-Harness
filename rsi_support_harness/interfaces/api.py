"""FastAPI /chat + SSE 骨架。

补会话基础：
- session store：同一 (customer_id, session_id) 复用同一个 service；
- 真流式：on_token -> SSE，不再切最终回复；
- 结构化返回：reply + citations + handoff + usage；
- /chat 加超时。

默认 demo 模式不调用真实模型；设置 CS_WEB_DEMO=0 才走真实 LLM。
"""

from __future__ import annotations

import asyncio
import json
import os
import queue
import sys
import threading
import time
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import JSONResponse, StreamingResponse

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rsi_support_harness.runtime.service import CustomerServiceSession
from corecoder.llm import LLM, LLMResponse, ToolCall
from corecoder.permissions import Permission
from rsi_support_harness.tools.cs import CS_TOOLS


class DemoLLM:
    """离线演示模型：按关键词走 3 个 Web 场景，不调用真实 API。"""

    model = "demo"
    total_prompt_tokens = 0
    total_completion_tokens = 0
    estimated_cost = None

    @staticmethod
    def _tool_results(messages) -> list[dict]:
        last_user = max(
            (i for i, m in enumerate(messages) if m.get("role") == "user"),
            default=-1,
        )
        return [
            m for m in messages[last_user + 1 :] if m.get("role") == "tool"
        ]

    @staticmethod
    def _stream(text: str, on_token) -> None:
        if not on_token:
            return
        delay = float(os.getenv("CS_DEMO_TOKEN_DELAY", "0") or 0)
        for i in range(0, len(text), 12):
            on_token(text[i : i + 12])
            if delay > 0:
                time.sleep(delay)

    def chat(self, messages, tools=None, on_token=None, on_reasoning=None):
        last_user = max(
            (i for i, m in enumerate(messages) if m.get("role") == "user"),
            default=-1,
        )
        text = str(messages[last_user].get("content", "")) if last_user >= 0 else ""
        tool_results = self._tool_results(messages)

        if "退款" in text:
            if not tool_results:
                return LLMResponse(
                    content="",
                    tool_calls=[
                        ToolCall(
                            id="demo-order-1",
                            name="query_order",
                            arguments={"order_id": "A1001", "customer_id": "C001"},
                        )
                    ],
                )
            if len(tool_results) == 1:
                return LLMResponse(
                    content="",
                    tool_calls=[
                        ToolCall(
                            id="demo-esc-1",
                            name="escalate",
                            arguments={
                                "reason": "refund_request",
                                "summary": "客户要求订单 A1001 退款",
                                "customer_id": "C001",
                            },
                        )
                    ],
                )
            content = "退款需要人工处理，请确认是否转人工。"
            self._stream(content, on_token)
            return LLMResponse(content=content)

        if "退货" in text:
            if not tool_results:
                return LLMResponse(
                    content="",
                    tool_calls=[
                        ToolCall(
                            id="demo-kb-1",
                            name="search_kb",
                            arguments={"query": text},
                        )
                    ],
                )
            chunk_id = "KB#return-policy-0"
            try:
                hits = json.loads(tool_results[-1].get("content") or "[]")
                if isinstance(hits, list) and hits:
                    chunk_id = hits[0].get("chunk_id", chunk_id)
            except (TypeError, ValueError):
                pass
            content = (
                "耳机签收后 7 天内，包装完整、配件齐全，"
                f"支持七天无理由退货。[{chunk_id}]"
            )
            self._stream(content, on_token)
            return LLMResponse(content=content)

        if "投诉" in text:
            if not tool_results:
                return LLMResponse(
                    content="",
                    tool_calls=[
                        ToolCall(
                            id="demo-esc-2",
                            name="escalate",
                            arguments={
                                "reason": "complaint",
                                "summary": "客户投诉",
                                "customer_id": "C001",
                            },
                        )
                    ],
                )
            content = "投诉已记录，请确认是否转人工。"
            self._stream(content, on_token)
            return LLMResponse(content=content)

        content = "这是 demo 回复：已收到您的问题，请提供订单号。"
        self._stream(content, on_token)
        return LLMResponse(content=content)


SESSIONS: dict[tuple[str, str], CustomerServiceSession] = {}
_SESSIONS_LOCK = threading.Lock()
CHAT_TIMEOUT_S = float(os.getenv("CS_WEB_TIMEOUT_S", "60"))
STREAM_TIMEOUT_S = float(os.getenv("CS_STREAM_TIMEOUT_S", "180"))


def make_service(customer_id: str = "C001", session_id: str | None = None):
    demo = os.getenv("CS_WEB_DEMO", "1") != "0"
    if demo:
        os.environ.setdefault("CS_KB_BACKEND", "keyword")
        llm = DemoLLM()
        tools = CS_TOOLS
        allow_kb = True
    else:
        from corecoder.config import Config

        cfg = Config.from_env()
        llm = LLM(model=cfg.model, api_key=cfg.api_key, base_url=cfg.base_url)
        tools = CS_TOOLS
        allow_kb = True
    return CustomerServiceSession(
        customer_id=customer_id,
        llm=llm,
        tools=tools,
        permission=Permission(allow_all=True),
        memory_enabled=False,
        allow_kb=allow_kb,
        session_id=session_id or customer_id,
        confirm_writes=True,
    )


def get_service(customer_id: str, session_id: str) -> CustomerServiceSession:
    key = (customer_id, session_id)
    with _SESSIONS_LOCK:
        service = SESSIONS.get(key)
        if service is None:
            service = make_service(customer_id, session_id)
            SESSIONS[key] = service
        return service


app = FastAPI(title="RSI Closed-Loop Support Harness API")


@app.get("/health")
def health():
    return {"status": "ok", "service": "rsi-support-harness-api"}


@app.post("/chat")
async def chat(payload: dict):
    customer_id = payload.get("customer_id", "C001")
    session_id = payload.get("session_id") or customer_id
    service = get_service(customer_id, session_id)
    if payload.get("cancel"):
        result = service.cancel_pending()
        if result is None:
            return JSONResponse(
                status_code=409,
                content={"error": "no_pending_confirmation"},
            )
        result["session_id"] = session_id
        return result
    if payload.get("confirm"):
        result = service.confirm_pending()
        if result is None:
            return JSONResponse(
                status_code=409,
                content={"error": "no_pending_confirmation"},
            )
        result["session_id"] = session_id
        return result
    message = str(payload.get("message") or "")
    try:
        result = await asyncio.wait_for(
            asyncio.to_thread(service.ask_with_meta, message),
            timeout=CHAT_TIMEOUT_S,
        )
    except asyncio.TimeoutError:
        return JSONResponse(
            status_code=504,
            content={"error": "timeout", "message": f"chat exceeded {CHAT_TIMEOUT_S}s"},
        )
    result["session_id"] = session_id
    return result


@app.post("/chat/stream")
def chat_stream(payload: dict):
    customer_id = payload.get("customer_id", "C001")
    session_id = payload.get("session_id") or customer_id
    service = get_service(customer_id, session_id)
    message = str(payload.get("message") or "")
    events: queue.Queue = queue.Queue()

    def worker():
        try:
            result = service.ask_with_meta(
                message,
                on_token=lambda token: events.put(("token", token)),
            )
            result["session_id"] = session_id
            events.put(("meta", result))
        except Exception as exc:  # noqa: BLE001
            events.put(("error", f"{type(exc).__name__}: {exc}"))
        finally:
            events.put(("done", None))

    threading.Thread(target=worker, daemon=True).start()

    def gen():
        deadline = time.monotonic() + STREAM_TIMEOUT_S
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                error = {
                    "error": "timeout",
                    "message": f"stream exceeded {STREAM_TIMEOUT_S}s",
                }
                yield "event: error\ndata: " + json.dumps(
                    error, ensure_ascii=False
                ) + "\n\n"
                break
            try:
                kind, data = events.get(timeout=min(remaining, 1.0))
            except queue.Empty:
                continue
            if kind == "token":
                text = json.dumps({"text": data}, ensure_ascii=False)
                yield f"event: token\ndata: {text}\n\n"
            elif kind == "meta":
                meta = json.dumps(data, ensure_ascii=False)
                yield f"event: meta\ndata: {meta}\n\n"
            elif kind == "error":
                error = json.dumps({"error": data}, ensure_ascii=False)
                yield f"event: error\ndata: {error}\n\n"
                break
            else:
                break
        yield "data: [DONE]\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream")
