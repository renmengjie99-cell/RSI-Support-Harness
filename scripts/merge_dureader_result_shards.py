"""Merge contiguous shard outputs from dureader_local_reader.py.

Usage:
  python scripts/merge_dureader_result_shards.py \
    --inputs shard0.json shard1.json shard2.json \
    --out evals/results/dureader_search5k_qwen7b_reader.json
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--inputs", nargs="+", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    payloads = [json.loads(Path(path).read_text(encoding="utf-8")) for path in args.inputs]
    metas = [payload.get("meta", {}) for payload in payloads]
    shards = [int(meta.get("shard_index", 0)) for meta in metas]
    ordered = [payload for _, payload in sorted(zip(shards, payloads), key=lambda pair: pair[0])]
    details = []
    for payload in ordered:
        details.extend(payload.get("details", []))
    merged = dict(ordered[0])
    meta = dict(merged.get("meta", {}))
    meta["num_shards"] = 1
    meta["shard_index"] = 0
    meta["merged_from"] = [str(path) for path in args.inputs]
    meta["generated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    merged["meta"] = meta
    merged["details"] = details
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(merged, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"merged {len(details)} details -> {out}")


if __name__ == "__main__":
    main()
