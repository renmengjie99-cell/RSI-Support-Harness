"""Compatibility exports for the four customer-service tools."""

from .product import QueryProductTool
from .order import QueryOrderTool
from .kb import SearchKBTool
from .escalate import EscalateTool


CS_TOOLS = [
    QueryProductTool(),
    QueryOrderTool(),
    SearchKBTool(),
    EscalateTool(),
]

__all__ = [
    "QueryProductTool",
    "QueryOrderTool",
    "SearchKBTool",
    "EscalateTool",
    "CS_TOOLS",
]
