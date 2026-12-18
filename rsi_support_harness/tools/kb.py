"""search_kb tool."""

import json
import os
from typing import ClassVar

from corecoder.tools.base import Tool
from .common import _front_matter, _keyword_hits


class SearchKBTool(Tool):
    name = "search_kb"
    permission_level = "read"
    side_effect = False
    read_only = True
    timeout_s = 30.0
    description = (
        "检索客服知识库（退换货、物流、发票、保修、价保、隐私、转人工）。"
        "政策类问题必须先调用；回答必须引用返回的 doc_id。"
    )
    parameters: ClassVar[dict] = {
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": "检索问题或关键词",
            },
            "top_k": {
                "type": "integer",
                "description": "返回条数，默认 3",
            },
        },
        "required": ["query"],
    }

    def execute(self, query: str, top_k: int = 3) -> str:
        backend = os.getenv("CS_KB_BACKEND", "vector").lower()
        if backend == "keyword":
            hits = _keyword_hits(query, max(1, top_k))
            if not hits:
                return "知识库没有相关内容。请转人工，不要编造政策。"
            return json.dumps(hits, ensure_ascii=False)

        from ..rag.store import get_default_store

        min_score = float(os.getenv("CS_KB_MIN_SCORE", "0.45"))

        try:
            store = get_default_store()
            hits = store.search_text(query, top_k=max(1, top_k))
        except Exception as exc:
            print(f"[search_kb] {type(exc).__name__}: {exc}", flush=True)
            return f"知识库检索失败：{exc}。请转人工，不要编造政策。"

        hits = [h for h in hits if h.get("score", 0.0) >= min_score]
        if not hits:
            return "知识库没有相关内容。请转人工，不要编造政策。"

        payload = [
            {
                "chunk_id": h["chunk_id"],
                "text": h["text"][:600],
                "score": round(h["score"], 4),
                "source": h.get("source", ""),
                "effective_date": h.get("effective_date", ""),
            }
            for h in hits
        ]
        return json.dumps(payload, ensure_ascii=False)
