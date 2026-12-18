"""E3: Product KB 检索工具（可选，不加入 CS_TOOLS，不影响主评测）。"""

from __future__ import annotations

import json
from typing import ClassVar

from rsi_support_harness.runtime.product_kb import ProductKB
from corecoder.tools.base import Tool


class SearchProductKBTool(Tool):
    name = "search_product_kb"
    permission_level = "read"
    read_only = True
    side_effect = False
    timeout_s = 10.0
    description = (
        "检索商品知识库，返回商品规格和 [P#goods_id] 引用。"
        "价格/库存只做参考，必须以 query_product 的实时结果为准。"
    )
    parameters: ClassVar[dict] = {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "商品名、SKU 或规格关键词"},
            "top_k": {"type": "integer", "description": "返回条数，默认 3"},
        },
        "required": ["query"],
    }

    def __init__(self, kb: ProductKB | None = None):
        self.kb = kb or ProductKB()

    def execute(self, query: str, top_k: int = 3) -> str:
        hits = self.kb.search(query, top_k=top_k)
        if not hits:
            return "商品知识库没有找到相关商品。"
        return json.dumps(hits, ensure_ascii=False)


PRODUCT_KB_TOOLS = [SearchProductKBTool()]
