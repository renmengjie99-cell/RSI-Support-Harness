"""Local-only React and RSI Closed-Loop Support Harness application. Run in a single process."""

import json
import os
import queue
import threading
import time
from contextlib import asynccontextmanager
from typing import Literal

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from rsi_support_harness.tools.common import _read_json
from rsi_support_harness.tools.kb import SearchKBTool
from rsi_support_harness.tools.order import QueryOrderTool

from .live_agent import (
    API_KEY,
    BASE,
    MODEL,
    ROOT,
    create_session,
    documents,
    message,
    parse,
    project,
    uid,
)


@asynccontextmanager
async def lifespan(app):
    # The workspace runs in its own process. Preserve other local proxy exclusions.
    defaults = {"CS_KB_BACKEND": "keyword"}
    for key in ("NO_PROXY", "no_proxy"):
        prior = os.getenv(key) or os.getenv(key.swapcase(), "")
        defaults[key] = ",".join(filter(None, [prior, "localhost", "127.0.0.1"]))
    original = {key: os.getenv(key) for key in defaults}
    os.environ.update(defaults)
    try:
        yield
    finally:
        for key, value in original.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


app = FastAPI(title="RSI Closed-Loop Support Harness · 本机联调", lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])
profiles = [
    ("C001", "林小满", "A1001"),
    ("C002", "陈宇航", "A1002"),
    ("C003", "许知夏", "A1003"),
    ("C007", "周一鸣", "A1008"),
    ("C004", "叶子", "A1004"),
    ("C006", "Alex Chen", "A1006"),
    ("C005", "沈青", "A1005"),
    ("C008", "可可", "A1009"),
]
sessions = {}
registry = threading.RLock()


@app.middleware("http")
async def local_only(req: Request, call_next):
    origin = req.headers.get("origin")
    if origin and origin not in (
        "http://" + req.headers.get("host", ""),
        "http://127.0.0.1:5187",
    ):
        return JSONResponse({"detail": "仅支持本地同源请求"}, status_code=403)
    if req.method == "POST" and "application/json" not in req.headers.get("content-type", ""):
        return JSONResponse({"detail": "仅接收 JSON"}, status_code=415)
    r = await call_next(req)
    r.headers["Cache-Control"] = "no-store"
    return r


class Conversation:
    def __init__(self, i):
        customer, name, order = profiles[i]
        self.id = uid()
        self.customer = customer
        self.order = order
        self.lock = threading.Lock()
        self.srv = None
        self.history = dict(
            id=self.id,
            name=name,
            customer=customer,
            order=order,
            face=i,
            messages=[],
            tags=[],
            state="ai",
            subject="等待客户提问。",
        )
        self.version = 0

    def update(self, entries, **fields):
        self.version += 1
        self.history = {
            **self.history,
            **fields,
            "version": self.version,
            "messages": [*self.history["messages"], *entries],
        }
        return self.history

    def run(self, req, emit):
        if req.version != self.version:
            raise HTTPException(409, "会话已更新，请刷新后重试。")
        s = self.history["state"]
        if req.customer_id != self.customer:
            raise HTTPException(403, "客户与会话不匹配。")
        if req.action:
            moves = {
                "manual": ("manual", "人工客服已接手"),
                "ai": ("ai", "已恢复 AI 接待"),
                "done": ("done", "会话已解决"),
                "resume": (self.history.get("prior", "ai"), "会话已重新打开"),
            }
            allowed = {
                "ai": {"manual", "done"},
                "manual": {"ai", "done"},
                "queue": {"manual", "done"},
                "done": {"resume"},
            }
            if req.action not in allowed.get(s, set()):
                raise HTTPException(409, "当前状态不能执行此操作。")
            state, text = moves[req.action]
            changes = {"state": state}
            if state == "done":
                changes["prior"] = s
            if req.action == "ai":
                changes["packet"] = None
            return self.update([message("event", text)], **changes)
        if s == "done":
            raise HTTPException(409, "请先重新打开会话。")
        if bool(req.decision) != (s == "confirm"):
            raise HTTPException(409, "确认状态已改变，请检查当前会话。")
        if not req.decision and not req.message.strip():
            raise HTTPException(400, "请输入消息。")
        if req.role == "agent" and s != "manual":
            raise HTTPException(409, "请先接手会话。")
        text = req.message.strip()
        if not req.decision and (req.role != "user" or s in ("manual", "queue")):
            if req.role != "note" and self.srv:
                self.srv.agent.messages.append(
                    {
                        "role": "assistant" if req.role == "agent" else "user",
                        "content": text,
                    }
                )
            return self.update([message(req.role, text)])
        if self.srv is None:
            self.srv = create_session(self.customer, self.id, self.order)
        srv = self.srv
        start = len(srv.state.tool_calls)
        at = time.monotonic()
        items = []
        changes = {}
        if req.decision:
            pend = srv.state.pending_confirmation
            if not pend or not req.confirmation or req.confirmation != pend.get("confirmation_id"):
                raise HTTPException(409, "待确认操作已变更。")
            srv.agent.llm.added = []
            if pend.get("expires_at", 0) <= time.time():
                srv.cancel_pending()
                return self.update(
                    [message("event", "确认已过期，未提交工单，请重新发起。")],
                    state="ai",
                )
            meta = srv.confirm_pending() if req.decision == "confirm" else srv.cancel_pending()
            if not meta:
                raise HTTPException(409, "本次确认已处理。")
        else:
            items.append(message("user", text))
            changes["subject"] = text
            srv.agent.llm.start(text, self.order)
            before = list(srv.agent.messages)
            try:
                meta = srv.ask_with_meta(
                    text,
                    on_tool=lambda name, args: emit("tool", dict(name=name)),
                    on_token=lambda t: None if srv.state.pending_confirmation else emit("token", dict(text=t)),
                )
            except Exception:
                # Discard a partial model turn, retaining completed dialogue on reconnect.
                self.srv = None
                if before:
                    self.srv = create_session(self.customer, self.id, self.order)
                    self.srv.agent.messages.extend(before)
                raise
        records = srv.state.tool_calls[start:]
        out = project(meta, records, srv, time.monotonic() - at)
        if req.decision == "cancel":
            out.update(text="已取消转人工，没有创建工单。", info="已取消转接")
        if req.decision:
            srv.agent.messages.append({"role": "assistant", "content": out["text"]})
        if out.get("order"):
            self.order = out["order"]
            changes["order"] = self.order
        state = "confirm" if meta.get("pending_confirmation") else "queue" if meta.get("handoff") else "ai"
        changes.update(state=state, packet=meta.get("handoff"))
        tags = [
            {
                "query_order": "订单查询",
                "query_product": "商品咨询",
                "search_kb": "政策咨询",
                "escalate": "人工服务",
            }.get(x)
            for x in out["tools"]
        ]
        if state == "confirm":
            tags.insert(0, "待确认")
        changes["tags"] = list(
            dict.fromkeys(t for t in tags + self.history["tags"] if t and (t != "待确认" or state == "confirm"))
        )[:2]
        return self.update([*items, out], **changes)


def new(i):
    with registry:
        c = Conversation(i)
        sessions[c.id] = c
        return c


for index in range(len(profiles)):
    new(index)


def get(sid):
    with registry:
        if sid not in sessions:
            raise HTTPException(404, "会话不存在。若服务已重启，请刷新页面。")
        return sessions[sid]


@app.get("/")
def home():
    page = ROOT / "frontend" / "dist" / "index.html"
    if not page.is_file():
        raise HTTPException(503, "请先在 web/frontend 目录运行 pnpm install 和 pnpm build。")
    return FileResponse(page)


@app.get("/api/health")
def health():
    ready = False
    try:
        with httpx.Client(timeout=3.0, trust_env=False) as client:
            headers = {"Authorization": f"Bearer {API_KEY}"} if API_KEY else {}
            info = client.get(BASE + "/models", headers=headers).raise_for_status().json()
            ready = any(entry.get("id") == MODEL for entry in info["data"])
    except Exception:
        pass
    return dict(service="RSI Closed-Loop Support Harness", model=MODEL, connected=ready, kb="keyword", demo=False)


@app.get("/api/workspace")
def workspace():
    with registry:
        return {
            "chats": [c.history for c in sessions.values()],
            "model": MODEL,
            "orders": [
                {k: o[k] for k in ("order_id", "items", "status_label")}
                for o in _read_json("orders.json")
                if o["order_id"] in {c.order for c in sessions.values()}
            ],
            "products": _read_json("products.json"),
            "docs": list(documents().values()),
        }


@app.get("/api/sessions/{sid}")
def snapshot(sid: str):
    return get(sid).history


@app.get("/api/sessions/{sid}/orders/{order_id}")
def lookup(sid: str, order_id: str):
    order = parse(QueryOrderTool().execute(order_id, get(sid).customer))
    if not order:
        raise HTTPException(404, "没有找到该客户的订单。")
    return order


@app.get("/api/knowledge")
def search(q: str = ""):
    ds = documents()
    if not q.strip():
        return list(ds.values())
    result = parse(SearchKBTool().execute(q, top_k=8)) or []
    return [ds[key] for r in result if (key := r["chunk_id"][3:].rsplit("-", 1)[0]) in ds]


class New(BaseModel):
    customer_id: str


@app.post("/api/sessions")
def create(p: New):
    for i, v in enumerate(profiles):
        if v[0] == p.customer_id:
            return new(i).history
    raise HTTPException(404, "未找到客户。")


class Turn(BaseModel):
    session_id: str
    customer_id: str
    version: int = 0
    message: str = Field(default="", max_length=1600)
    role: Literal["user", "agent", "note"] = "user"
    action: Literal["manual", "ai", "done", "resume"] | None = None
    decision: Literal["confirm", "cancel"] | None = None
    confirmation: str | None = None


def execute(req, emit):
    c = get(req.session_id)
    if not c.lock.acquire(blocking=False):
        raise HTTPException(409, "上一轮仍在运行，请稍后刷新。")
    try:
        return c.run(req, emit)
    finally:
        c.lock.release()


@app.post("/api/chat")
def chat(req: Turn):
    return execute(req, lambda *a: None)


@app.post("/api/chat/stream")
def stream(req: Turn):
    events = queue.Queue()

    def emit(kind, data):
        events.put((kind, data))

    def worker():
        try:
            emit("meta", execute(req, emit))
        except HTTPException as exc:
            emit("error", dict(error=exc.detail))
        except Exception as exc:
            print("Agent error:", type(exc).__name__, flush=True)
            emit(
                "error",
                dict(error="模型或工具请求失败，请检查 SSH 隧道与推理服务后重试。"),
            )
        finally:
            emit("done", None)

    threading.Thread(target=worker, daemon=True).start()

    def gen():
        while True:
            try:
                kind, data = events.get(timeout=8)
            except queue.Empty:
                yield ": keepalive\n\n"
                continue
            if kind == "done":
                yield "data: [DONE]\n\n"
                return
            yield f"event: {kind}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})
