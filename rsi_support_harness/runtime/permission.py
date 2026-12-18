from corecoder.permissions import Permission


class CSPermission(Permission):
    # 查询类只读；escalate 会写工单，需要确认；资金/删除类默认 dangerous。
    READ_ONLY = Permission.READ_ONLY | {"query_product", "query_order", "search_kb"}
    WRITE = {"escalate"}
    DANGEROUS = frozenset()
