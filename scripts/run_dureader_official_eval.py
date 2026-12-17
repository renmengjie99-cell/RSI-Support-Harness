"""Run the official DuReader evaluator and write clean JSON.

This wraps `evals/du_official/dureader_eval.py` (copied from the official
DuReader 2.0 repo) so that absent sources (e.g. zhidao when evaluating only
search) become null instead of NaN.

Usage:
  python scripts/run_dureader_official_eval.py \
    --pred evals/results/dureader_official_pred_100.jsonl \
    --ref evals/results/dureader_official_ref_100.jsonl \
    --task main \
    --out evals/results/dureader_official_eval_100.json
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

from evals.du_official.dureader_eval import (
    format_metrics,
    get_metrics,
    read_file,
)


def _clean(value):
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    if isinstance(value, dict):
        return {key: _clean(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_clean(item) for item in value]
    return value


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pred", required=True)
    ap.add_argument("--ref", required=True)
    ap.add_argument("--task", default="main")
    ap.add_argument("--out", default="evals/results/dureader_official_eval.json")
    args = ap.parse_args()

    task = args.task.lower().replace("_", "")
    pred_result = read_file(args.pred, task)
    ref_result = read_file(args.ref, task, is_ref=True)
    sources = ["both", "search", "zhidao"]
    if task not in {"main", "all"}:
        sources = ["both"]
    metrics = {
        source: get_metrics(pred_result, ref_result, task, source)
        for source in sources
    }
    payload = {
        "task": task,
        "pred": args.pred,
        "ref": args.ref,
        "metrics": _clean(metrics),
        "official_format": _clean(format_metrics(metrics, task, None)),
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload["official_format"], ensure_ascii=False, indent=2))
    print(f"written: {out}")


if __name__ == "__main__":
    main()
