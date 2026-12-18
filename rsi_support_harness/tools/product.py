"""query_product tool."""

import json
from typing import ClassVar

from corecoder.tools.base import Tool
from .common import _read_json


class QueryProductTool(Tool):
    name = "query_product"
    permission_level = "read"
    side_effect = False
    read_only = True
    timeout_s = 10.0
    description = (
        "按 SKU 或商品名关键词查询商品价格、库存和属性。"
        "价格和库存必须以本工具结果为准，不要编造。"
    )
    parameters: ClassVar[dict] = {
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": "SKU 或商品名关键词，例如 X1 或 降噪",
            },
        },
        "required": ["query"],
    }

    def execute(self, query: str) -> str:
        q = query.strip().lower()
        if not q:
            return "请提供商品名或 SKU。"
        products = _read_json("products.json")

        # 精确 SKU / 名称优先，避免 "X1" 命中 "X10"。
        exact = [
            p
            for p in products
            if p["sku"].lower() == q or p["name"].lower() == q
        ]
        if exact:
            return json.dumps(exact[:5], ensure_ascii=False)

        hits = [
            p
            for p in products
            if q in p["sku"].lower() or q in p["name"].lower()
        ]
        if not hits:
            return (
                f"未找到商品：{query}。不要编造价格，"
                "请让客户提供更准确的名字或转人工。"
            )
        return json.dumps(hits[:5], ensure_ascii=False)
