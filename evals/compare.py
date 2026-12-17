"""P0: 通用结果对比（McNemar + 指标 delta）。

用法：
    python evals/compare.py --a evals/results/B4_harness.json \
        --b evals/results/B5_guards_c3_active.json \
        --out evals/results/compare_b4_b5.json
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path


def load(path: str, key: str = "") -> tuple[dict, dict, dict]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if key:
        report_key = key
    elif "memory_off" in payload:
        report_key = "memory_off"
    elif "memory_on" in payload:
        report_key = "memory_on"
    else:
        report_key = next(k for k in payload if k != "meta")
    report = payload[report_key]
    details = {row["id"]: row for row in report["details"]}
    return details, report["summary"], payload.get("meta", {})


def mcnemar_exact(b: int, c: int) -> float:
    """双侧精确 McNemar；b/c 是两种方向的 discordant 数。"""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / (2 ** n)
    return min(1.0, 2 * tail)


def metric(summary: dict, *path, default=0.0):
    value = summary
    for key in path:
        if not isinstance(value, dict):
            return default
        value = value.get(key, default)
    return value


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--a", required=True, help="baseline result JSON")
    ap.add_argument("--b", required=True, help="candidate result JSON")
    ap.add_argument("--key", default="", help="memory_off / memory_on；默认自动")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    a_details, a_summary, a_meta = load(args.a, args.key)
    b_details, b_summary, b_meta = load(args.b, args.key)
    ids = sorted(set(a_details) & set(b_details))
    if not ids:
        raise SystemExit("两份结果没有共同 scenario id")

    a_pass = sum(int(a_details[i]["passed"]) for i in ids)
    b_pass = sum(int(b_details[i]["passed"]) for i in ids)
    only_b = sum(
        1 for i in ids if b_details[i]["passed"] and not a_details[i]["passed"]
    )
    only_a = sum(
        1 for i in ids if a_details[i]["passed"] and not b_details[i]["passed"]
    )
    p_value = mcnemar_exact(only_b, only_a)

    result = {
        "baseline": {
            "path": args.a,
            "baseline_id": a_meta.get("baseline_id"),
            "success": a_summary["completion_rate"],
            "passed": a_summary["passed"],
            "total": a_summary["total"],
            "p95_ms": metric(a_summary, "latency", "p95_ms"),
            "avg_cost_per_success": a_summary.get("avg_cost_per_success", 0.0),
        },
        "candidate": {
            "path": args.b,
            "baseline_id": b_meta.get("baseline_id"),
            "success": b_summary["completion_rate"],
            "passed": b_summary["passed"],
            "total": b_summary["total"],
            "p95_ms": metric(b_summary, "latency", "p95_ms"),
            "avg_cost_per_success": b_summary.get("avg_cost_per_success", 0.0),
        },
        "paired": {
            "n": len(ids),
            "discordant_candidate_win": only_b,
            "discordant_baseline_win": only_a,
            "mcnemar_p": round(p_value, 4),
        },
        "delta": {
            "completion_rate": round(
                b_summary["completion_rate"] - a_summary["completion_rate"], 4
            ),
            "p95_ms": round(
                metric(b_summary, "latency", "p95_ms")
                - metric(a_summary, "latency", "p95_ms"),
                2,
            ),
            "avg_cost_per_success": round(
                b_summary.get("avg_cost_per_success", 0.0)
                - a_summary.get("avg_cost_per_success", 0.0),
                6,
            ),
        },
    }

    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(f"written: {out}")


if __name__ == "__main__":
    main()
