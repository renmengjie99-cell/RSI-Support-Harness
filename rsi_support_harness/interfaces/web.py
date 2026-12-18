"""Streamlit 单页 demo。

运行：
    streamlit run rsi_support_harness/interfaces/web.py

通过 FastAPI /chat 接同一 service，不在页面里重写 Agent。
增加：引用展示、转人工/确认按钮、HandoffPacket 展示。
"""

from __future__ import annotations

import os
import uuid

import httpx
import streamlit as st

API = os.getenv("CS_API_URL", "http://127.0.0.1:8000")

st.set_page_config(page_title="RSI Closed-Loop Support Harness 客服 Demo", page_icon="💬")
st.title("RSI Closed-Loop Support Harness 客服 Demo")

if "messages" not in st.session_state:
    st.session_state.messages = []
if "session_id" not in st.session_state:
    st.session_state.session_id = f"C001-{uuid.uuid4().hex[:8]}"
if "last_meta" not in st.session_state:
    st.session_state.last_meta = None


def post_chat(payload: dict) -> dict:
    resp = httpx.post(f"{API}/chat", json=payload, timeout=60)
    resp.raise_for_status()
    return resp.json()


def render_meta(meta: dict | None) -> None:
    if not meta:
        return

    citations = meta.get("citations") or []
    if citations:
        with st.expander(f"引用（{len(citations)}）"):
            for citation in citations:
                st.markdown(
                    f"- `{citation.get('chunk_id', '')}` "
                    f"{citation.get('source', '')} "
                    f"{citation.get('effective_date', '')}"
                )

    handoff = meta.get("handoff")
    if handoff:
        st.success(
            "已转人工："
            f"{handoff.get('escalation_reason', '')}；"
            f"工单 {handoff.get('ticket_id', '')}"
        )
        with st.expander("HandoffPacket"):
            st.json(handoff)

    pending = meta.get("pending_confirmation")
    if pending:
        st.warning(
            "需要确认："
            f"{pending.get('tool', '')} {pending.get('arguments', {})}"
        )
        if st.button("确认执行", key="confirm-pending"):
            try:
                confirmed = post_chat(
                    {
                        "customer_id": "C001",
                        "session_id": st.session_state.session_id,
                        "confirm": True,
                    }
                )
            except Exception as exc:  # noqa: BLE001
                st.error(f"确认失败：{type(exc).__name__}: {exc}")
            else:
                st.session_state.last_meta = confirmed
                st.session_state.messages.append(
                    {"role": "assistant", "content": confirmed.get("reply", "")}
                )
                st.rerun()


for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.write(message["content"])

text = st.chat_input("输入客户问题")
if text:
    st.session_state.messages.append({"role": "user", "content": text})
    with st.chat_message("user"):
        st.write(text)
    try:
        data = post_chat(
            {
                "customer_id": "C001",
                "session_id": st.session_state.session_id,
                "message": text,
            }
        )
        reply = data.get("reply", "")
        st.session_state.last_meta = data
    except Exception as exc:  # noqa: BLE001
        reply = f"请求失败：{type(exc).__name__}: {exc}"
        st.session_state.last_meta = None
    st.session_state.messages.append({"role": "assistant", "content": reply})
    with st.chat_message("assistant"):
        st.write(reply)

render_meta(st.session_state.last_meta)
