"""E3: Product KB 检索（可选，不计主评测）。

Product KB 与 Policy KB 分开：
- 商品事实 -> Product KB，引用 [P#goods_id]；
- 政策结论 -> Policy KB，引用 [KB#chunk_id]；
- price/stock 只做参考，实时以 query_product 为准。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DIR = ROOT / "kb" / "product"

_PRODUCT_CITATION_RE = re.compile(r"\[(P#[A-Za-z0-9._-]+)\]")


class ProductKB:
    def __init__(self, directory: str | Path | None = None):
        self.directory = Path(directory or DEFAULT_DIR)
        self.records = self._load()

    def _load(self) -> list[dict]:
        if not self.directory.exists():
            return []
        records = []
        for path in sorted(self.directory.glob("*.json")):
            if path.name == "index.json":
                continue
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if record.get("goods_id"):
                records.append(record)
        return records

    def get(self, goods_id: str) -> dict | None:
        target = (goods_id or "").strip().upper()
        for record in self.records:
            if str(record.get("goods_id", "")).upper() == target:
                return self._hit(record)
        return None

    def search(self, query: str, top_k: int = 3) -> list[dict]:
        query = (query or "").strip()
        if not query:
            return []
        lowered = query.lower()
        qchars = {char for char in lowered if not char.isspace()}
        scored = []
        for record in self.records:
            text = json.dumps(record, ensure_ascii=False).lower()
            score = len(qchars & set(text))
            goods_id = str(record.get("goods_id", "")).lower()
            name = str(record.get("name", "")).lower()
            if goods_id and goods_id in lowered:
                score += 10
            if name and (name in lowered or lowered in name):
                score += 5
            if score:
                scored.append((score, record))
        scored.sort(key=lambda item: (-item[0], item[1].get("goods_id", "")))
        return [self._hit(record) for _, record in scored[: max(1, top_k)]]

    @staticmethod
    def _hit(record: dict) -> dict:
        goods_id = record.get("goods_id", "")
        return {
            "citation": f"P#{goods_id}",
            "goods_id": goods_id,
            "name": record.get("name", ""),
            "specs": record.get("specs", {}),
            "price": record.get("price"),
            "stock": record.get("stock"),
            "updated_at": record.get("updated_at", ""),
            "source": record.get("source", ""),
            "note": "price/stock 为参考值，实时以 query_product 为准",
        }

    @staticmethod
    def citations_from_text(text: str) -> list[str]:
        return list(dict.fromkeys(_PRODUCT_CITATION_RE.findall(text or "")))
