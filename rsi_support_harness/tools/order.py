"""query_order tool."""

import json
from typing import ClassVar

from corecoder.tools.base import Tool
from .common import _read_json


class QueryOrderTool(Tool):
    name = "query_order"
    permission_level = "read"
    side_effect = False
    read_only = True
    timeout_s = 10.0
    description = (
        "按订单号查询订单状态、物流、是否可退换。"
        "如果提供 customer_id，会校验订单归属；订单状态必须以本工具结果为准。"
    )
    parameters: ClassVar[dict] = {
        "type": "object",
        "properties": {
            "order_id": {
                "type": "string",
                "description": "订单号，例如 A1001",
            },
            "customer_id": {
                "type": "string",
                "description": "当前客户 ID，例如 C001；用于防止跨客户查询",
            },
        },
        "required": ["order_id"],
    }

    def execute(self, order_id: str, customer_id: str | None = None) -> str:
        orders = {o["order_id"].upper(): o for o in _read_json("orders.json")}
        order = orders.get(order_id.strip().upper())
        if order is None:
            return f"未找到订单：{order_id}。请让客户核对订单号，或转人工。"
        if customer_id and order["customer_id"].upper() != customer_id.strip().upper():
            return (
                "订单不属于当前客户，已拒绝查询。"
                "不要向客户透露订单信息，必要时转人工。"
            )
        return json.dumps(order, ensure_ascii=False)
