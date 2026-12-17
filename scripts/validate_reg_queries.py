"""Validate the regulations query bank and print split counts."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from evals.regulations_smoke import DEFAULT_QUERY_FILE, load_query_bank  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("path", nargs="?", default=str(DEFAULT_QUERY_FILE))
    ap.add_argument(
        "--out",
        default=str(ROOT / "public_data" / "manifests" / "regulations_queries_2026-12-11.json"),
    )
    args = ap.parse_args()

    path = Path(args.path)
    records = load_query_bank(path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()

    print(f"file={path}")
    print(f"sha256={digest}")
    print(f"total={len(records)}")
    print("by_split:", dict(Counter(record["split"] for record in records)))
    print(
        "by_law:",
        dict(
            Counter(
                record["law_id"] or "ABSTAIN"
                for record in records
                if record["answerable"]
            )
        ),
    )
    print("by_type:", dict(Counter(record["type"] for record in records)))

    for split in ("dev", "test"):
        groups = sorted(
            record["group"]
            for record in records
            if record["answerable"] and record["split"] == split
        )
        print(f"{split}_groups={len(groups)}")
        for group in groups:
            print(f"  {group}")

    manifest = {
        "query_file": str(path),
        "sha256": digest,
        "total": len(records),
        "by_split": dict(Counter(record["split"] for record in records)),
        "by_law": dict(
            Counter(
                record["law_id"] or "ABSTAIN"
                for record in records
                if record["answerable"]
            )
        ),
        "by_type": dict(Counter(record["type"] for record in records)),
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"manifest={out}")


if __name__ == "__main__":
    main()
