"""The production RSI Closed-Loop Support Harness loop with web-specific result projection and tool checks."""

import json
import os
import re
import time
import uuid
from pathlib import Path

from corecoder.llm import LLM, ToolCall
from corecoder.permissions import Permission
from rsi_support_harness.runtime.audit import AuditLogger
from rsi_support_harness.runtime.service import CustomerServiceSession
from rsi_support_harness.tools.common import DATA_DIR, _front_matter
from rsi_support_harness.tools.cs import CS_TOOLS

ROOT = Path(__file__).resolve().parents[1]
MODEL = os.getenv("SL_WEB_MODEL", "Qwen2.5-14B-Instruct")
BASE = os.getenv("SL_WEB_BASE_URL", "http://127.0.0.1:18298/v1").rstrip("/")
API_KEY = os.getenv("SL_WEB_API_KEY", "")


def uid():
    return uuid.uuid4().hex


def message(role, text, **kw):
    return dict(id=uid(), role=role, text=text, time=time.strftime("%H:%M"), **kw)


def parse(value):
    try:
        return json.loads(value)
    except (ValueError, TypeError):
        return None


def documents():
    out = {}
    for f in sorted((DATA_DIR / "kb").glob("*.md")):
        meta, text = _front_matter(f.read_text(encoding="utf-8"))
        out[f.stem] = dict(
            id=f.stem,
            title=meta.get("title", f.stem),
            text=text.strip(),
            source=meta.get("source", ""),
            effective=meta.get("effective_date", ""),
        )
    return out


# Keep explicit grounding requirements in the backend. Only missing calls are added,
# and they still go through CustomerAgent's permissions, tool executor and audit path.
TOPICS = [
    (
        r"退货|换货|退换|退回|几天能退|能退|可以退|拆开|拆封|无理由|能换|想退|退一下|七天",
        "退换货政策 七天无理由",
    ),
    (r"保修|质保|维修|修理", "保修"),
    (r"发票|开票|税号", "发票"),
    (r"发货时间|多久发货|包邮|运费|配送时效|物流时效", "物流与配送 运费"),
    (r"优惠|用券|会员|积分", "优惠券与会员"),
    (r"价保|保价|差价|降价", "价保规则"),
    (r"隐私|个人信息", "隐私"),
]
CITE = re.compile(r"\[(?:KB|P)#[^\]\r\n]+\]", re.I)


class Grounding:
    def __init__(self, native, state):
        self.native, self.state = native, state

    def __getattr__(self, name):
        return getattr(self.native, name)

    def start(self, text, order):
        self.text, self.order = text, order
        self.seen, self.added = set(), []
        self.required = {}
        topic = next((k for r, k in TOPICS if re.search(r, text)), None)
        order_id = re.search(r"(?i)A\d{4,}", text)
        if order_id or re.search(
            "查.{0,5}(快递|物流|订单)|到哪|签收了吗|发货了吗|运单|订单状态|查单|我的订单|我的快递|退款进度",
            text,
        ):
            self.required["query_order"] = {"order_id": order_id.group().upper() if order_id else order}
        sku = re.search(r"(?i)X\d+", text)
        if sku and not order_id and not topic:
            self.required["query_product"] = {"query": sku.group().upper()}
        if topic:
            self.required["search_kb"] = {"query": topic + " " + text, "top_k": 3}
        if re.search(r"转人工|人工客服|找人工|我要投诉|(?:申请|我要|帮我|我要办|想办).{0,22}退款", text) and not re.search(
            "不要|不想|不用|无需|不需要|怎么|如何|能否|取消", text
        ):
            self.required["escalate"] = {
                "reason": "refund_request" if "退款" in text else "human_request",
                "summary": text[:220],
            }

    def chat(self, messages, tools=None, on_token=None, on_reasoning=None, **kwargs):
        missing = set(self.required) - self.seen
        waiting = bool(self.state.pending_confirmation)
        if waiting:
            missing.clear()
        # Don't show ungrounded drafts from a model round that still needs a tool.
        chunks = []
        reply = self.native.chat(
            messages,
            tools=None if waiting else tools,
            on_token=chunks.append if missing else on_token,
            on_reasoning=on_reasoning,
            **kwargs,
        )
        calls = list(reply.tool_calls)
        if waiting:
            calls = []
        provided = {tc.name for tc in calls}
        for name, args in self.required.items():
            if name in missing and name not in provided:
                calls.append(ToolCall("call_" + uid()[:12], name, args.copy()))
                self.added.append(name)
        if calls:
            for tc in calls:
                if tc.name in ("query_order", "escalate"):
                    tc.arguments["customer_id"] = self.state.customer_id
                if tc.name == "query_order" and tc.name in self.required:
                    tc.arguments["order_id"] = self.required[tc.name]["order_id"]
                if tc.name == "search_kb":
                    tc.arguments["top_k"] = 3
                    if tc.name in self.required:
                        tc.arguments["query"] = self.required[tc.name]["query"]
                self.seen.add(tc.name)
            reply.content = ""
        elif missing and on_token:
            for s in chunks:
                on_token(s)
        reply.tool_calls = calls
        return reply


def create_session(customer, sid, order):
    # The workspace has its own model settings and must never fall back to DemoLLM.
    llm = LLM(model=MODEL, api_key=API_KEY or "unused-local", base_url=BASE)
    llm.client = llm.client.with_options(max_retries=0, timeout=140)
    srv = CustomerServiceSession(
        customer_id=customer,
        session_id=sid,
        llm=llm,
        tools=CS_TOOLS,
        permission=Permission(allow_all=True),
        memory_enabled=False,
        allow_kb=True,
        confirm_writes=True,
        confirm_policy_escalations=True,
        audit=AuditLogger(ROOT.parent / "logs" / "web-audit.jsonl"),
    )
    srv.agent.llm = Grounding(srv.agent.llm, srv.state)
    srv.agent._system += (
        "\n# 当前工作台\n当前客户为 " + customer + "，其默认订单是 " + order + "。"
        "只有用户明确询问订单状态、物流、发货进度，或明确要针对该订单办理退换/售后时才调用 query_order；"
        "用户只是询问退换货政策、保修、发票等通用规则时，只调用 search_kb，不要自动查询默认订单。"
        "回答订单状态前必须在本轮调用 query_order。用户询问政策、拆封退换等问题时必须调用 search_kb。"
        "只能按本轮返回的政策正文回答，不得根据常识补充限制。引用使用本轮返回的完整 chunk_id。"
        "订单查询无需政策引用。需要人工处理退款申请、投诉或要求人工时调用 escalate。"
        "通用政策咨询不要转人工；工具提示等待确认时仅询问是否转接，不能宣称已成功。"
        "中文回答请简洁，控制在三句话内。"
    )
    return srv


def project(meta, records, srv, elapsed):
    tools = [r.name for r in records]
    pending = meta.get("pending_confirmation")
    packet = meta.get("handoff")
    item = message(
        "ai",
        "",
        via="API",
        latency=round(elapsed * 1000),
        usage=meta.get("usage", {}),
        runId=meta.get("run_id"),
        tools=tools,
        checked=srv.agent.llm.added.copy(),
    )
    item["text"] = re.sub(r" +([，。！？])", r"\1", CITE.sub("", meta.get("reply", "")).strip())
    hits = {}
    for record in records:
        res = parse(record.result)
        if record.name == "query_order" and isinstance(res, dict) and res.get("customer_id") == srv.customer_id:
            item["order"] = res["order_id"]
            item["orderData"] = res
        if record.name == "query_product" and isinstance(res, list) and res:
            item["product"] = res[0]["sku"]
        if record.name == "search_kb" and isinstance(res, list):
            for h in res:
                hits[h["chunk_id"]] = h
    valid = [code for code in hits if f"[{code}]" in meta.get("reply", "")]
    if hits:
        ids = valid or [next(iter(hits))]
        item.update(
            code=ids[0],
            ref=ids[0][3:].rsplit("-", 1)[0],
            references=ids,
            retrieved=list(hits),
            sourceLabel="回答引用" if valid else "检索依据",
        )
    if pending:
        item.update(action="confirm", confirmation=pending["confirmation_id"])
        item["info"] = "等待确认 · " + pending["tool"]
        prefix = "未在当前客户名下查到对应订单。" if "query_order" in tools and not item.get("order") else ""
        item["text"] = prefix + "我可以把本次问题交给人工客服继续处理。是否提交工单？"
    elif packet:
        item.update(packet=packet, action="handoff", info="已转交人工")
        item["text"] = "已提交人工服务单，请在会话中等待客服回复。"
    else:
        item["info"] = " → ".join(tools) or "模型回复"
    return item
