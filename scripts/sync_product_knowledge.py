"""E3: Product KB 同步最小版。

从 mock 商品目录 `data/mock/products.json` 生成 Product KB 样例：
    kb/product/X1.json、X2.json、X3.json、index.json

Product KB 字段（schema）：
    goods_id / name / specs / price / stock / updated_at / source
引用格式：[P#X1]

注意：price/stock 是参考值，实时价格/库存以 query_product 为准；
本脚本不接真实商品 API，样例不计入主 TSR/public final。
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRODUCTS = ROOT / "data" / "mock" / "products.json"
DEFAULT_OUT = ROOT / "kb" / "product"
DEFAULT_SKUS = ("X1", "X2", "X3")


def _product_record(product: dict, now: str) -> dict:
    return {
        "goods_id": product["sku"],
        "name": product["name"],
        "specs": {
            **dict(product.get("attributes") or {}),
            "description": product.get("description", ""),
        },
        "price": product.get("price"),
        "stock": product.get("stock"),
        "updated_at": now,
        "source": "product_api",
    }


def sync(skus=None, out_dir: str | Path | None = None) -> dict:
    products = json.loads(PRODUCTS.read_text(encoding="utf-8"))
    by_sku = {product["sku"]: product for product in products}
    wanted = list(skus or DEFAULT_SKUS)
    out = Path(out_dir or DEFAULT_OUT)
    out.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    written = []
    for sku in wanted:
        product = by_sku.get(sku)
        if product is None:
            continue
        record = _product_record(product, now)
        path = out / f"{sku}.json"
        path.write_text(
            json.dumps(record, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        written.append(
            {
                "goods_id": sku,
                "path": str(path),
                "citation": f"P#{sku}",
                "price": record["price"],
                "stock": record["stock"],
            }
        )

    manifest = {
        "generated_at": now,
        "source": "product_api",
        "count": len(written),
        "skus": [item["goods_id"] for item in written],
        "note": "price/stock 为参考值，实时以 query_product 为准",
    }
    (out / "index.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return {"out_dir": str(out), "written": written, "manifest": manifest}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--skus",
        default=",".join(DEFAULT_SKUS),
        help="逗号分隔的 SKU，默认 X1,X2,X3",
    )
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args()
    skus = [item.strip() for item in args.skus.split(",") if item.strip()]
    result = sync(skus=skus, out_dir=args.out)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
