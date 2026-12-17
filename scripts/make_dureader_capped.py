"""Create a deterministic capped DuReader retrieval/reader subset.

Usage:
  python scripts/make_dureader_capped.py \
    --result evals/results/dureader_search5k_dense_top20.json \
    --suite evals/public_suite/scenarios_public_rag_dureader_search5k_all.jsonl \
    --limit 1000 --seed 42 \
    --out-result evals/results/dureader_search1k_dense_top20.json \
    --out-suite evals/public_suite/scenarios_public_rag_dureader_search1k_all.jsonl
"""

from __future__ import annotations

import argparse
import json
import random
from collections import Counter
from pathlib import Path


def _load_jsonl(path: Path) -> list[dict]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    ap.add_argument("--suite", required=True)
    ap.add_argument("--limit", type=int, default=1000)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out-result", required=True)
    ap.add_argument("--out-suite", required=True)
    args = ap.parse_args()

    payload = json.loads(Path(args.result).read_text(encoding="utf-8"))
    suite = _load_jsonl(Path(args.suite))
    suite_by_id = {row["id"]: row for row in suite}
    details = payload["details"]
    if args.limit >= len(details):
        selected = details
    else:
        rng = random.Random(args.seed)
        # Stratify by question_type so ENTITY/YES_NO are not lost.
        groups: dict[str, list[dict]] = {}
        for item in details:
            qtype = suite_by_id.get(item["id"], {}).get("question_type") or "UNKNOWN"
            groups.setdefault(qtype, []).append(item)
        selected = []
        total = len(details)
        for qtype in sorted(groups):
            group = groups[qtype]
            take = max(1, round(args.limit * len(group) / total))
            take = min(take, len(group))
            selected.extend(rng.sample(group, take))
        # Adjust to exact limit if rounding over/under.
        remaining = [item for item in details if item not in selected]
        rng.shuffle(selected)
        rng.shuffle(remaining)
        if len(selected) > args.limit:
            selected = selected[: args.limit]
        while len(selected) < args.limit and remaining:
            selected.append(remaining.pop())
        selected.sort(key=lambda item: item["id"])

    selected_ids = {item["id"] for item in selected}
    suite_selected = [row for row in suite if row["id"] in selected_ids]
    out_result = dict(payload)
    out_result["details"] = selected
    out_result.setdefault("meta", {})
    out_result["meta"] = dict(out_result["meta"])
    out_result["meta"]["capped_from"] = args.result
    out_result["meta"]["capped_limit"] = args.limit
    out_result["meta"]["capped_seed"] = args.seed

    result_path = Path(args.out_result)
    suite_path = Path(args.out_suite)
    result_path.parent.mkdir(parents=True, exist_ok=True)
    suite_path.parent.mkdir(parents=True, exist_ok=True)
    result_path.write_text(json.dumps(out_result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with suite_path.open("w", encoding="utf-8") as handle:
        for row in suite_selected:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    print(
        json.dumps(
            {
                "selected": len(selected),
                "suite_rows": len(suite_selected),
                "question_types": dict(
                    Counter(
                        suite_by_id.get(item["id"], {}).get("question_type", "UNKNOWN")
                        for item in selected
                    )
                ),
                "result": str(result_path),
                "suite": str(suite_path),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
