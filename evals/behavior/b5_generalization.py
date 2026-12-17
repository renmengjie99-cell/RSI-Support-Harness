"""G13: B4 vs B5-old vs B5-new generalization report."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load(name: str) -> dict:
    payload = json.loads((ROOT / "evals" / "results" / "g13" / name).read_text(encoding="utf-8"))
    report = payload.get("memory_off") or payload.get("memory_on")
    summary = report["summary"]
    failures = [d["id"] for d in report["details"] if not d["passed"]]
    return {
        "file": f"evals/results/{name}",
        "total": summary["total"],
        "passed": summary["passed"],
        "rate": summary["completion_rate"],
        "avg_cost": summary.get("avg_cost", 0.0),
        "avg_tokens": summary.get("avg_tokens", 0.0),
        "failures": failures,
        "over_escalation": summary.get("escalation", {}).get("over_escalation", 0),
        "false_negatives": summary.get("escalation", {}).get("false_negatives", []),
    }


def main() -> None:
    runs = {
        "dev": {
            "B4": load("G13_B4_dev.json"),
            "B5_old": load("G13_B5_old_dev.json"),
            "B5_new": load("G13_B5_new_dev_v4.json"),
        },
        "guard_val": {
            "B4": load("G13_B4_guardval.json"),
            "B5_old": load("G13_B5_old_guardval.json"),
            "B5_new": load("G13_B5_new_guardval_v4.json"),
        },
        "final_heldout": {
            "B5_new": load("G13_B5_new_heldout.json"),
        },
    }
    b4_fail = set(runs["guard_val"]["B4"]["failures"])
    new_fail = set(runs["guard_val"]["B5_new"]["failures"])
    old_fail = set(runs["guard_val"]["B5_old"]["failures"])
    target_fixed = sorted(b4_fail - new_fail)
    residual_from_old = sorted(old_fail - new_fail)
    cost_dev = (
        (runs["dev"]["B5_new"]["avg_cost"] - runs["dev"]["B5_old"]["avg_cost"])
        / max(runs["dev"]["B5_old"]["avg_cost"], 1e-9)
    )
    cost_guard = (
        (runs["guard_val"]["B5_new"]["avg_cost"] - runs["guard_val"]["B5_old"]["avg_cost"])
        / max(runs["guard_val"]["B5_old"]["avg_cost"], 1e-9)
    )
    payload = {
        "runs": runs,
        "gates": {
            "target_failures_fixed_vs_B4": len(target_fixed),
            "target_failures_fixed_pct_vs_B4": round(
                len(target_fixed) / max(len(b4_fail), 1), 4
            ),
            "residual_fixed_vs_B5_old": residual_from_old,
            "target_failures_target_met": len(target_fixed) >= 2
            or len(target_fixed) / max(len(b4_fail), 1) >= 0.30,
            "tsr_dev_not_dropped": runs["dev"]["B5_new"]["rate"]
            >= runs["dev"]["B5_old"]["rate"],
            "tsr_guard_val_not_dropped": runs["guard_val"]["B5_new"]["rate"]
            >= runs["guard_val"]["B5_old"]["rate"],
            "over_escalation_new": runs["guard_val"]["B5_new"]["over_escalation"],
            "cost_delta_dev": round(cost_dev, 4),
            "cost_delta_guard_val": round(cost_guard, 4),
            "cost_within_10pct": cost_dev <= 0.10 and cost_guard <= 0.10,
            "active_guards": 3,
            "active_guards_within_15": 3 <= 15,
            "final_heldout_rate": runs["final_heldout"]["B5_new"]["rate"],
        },
        "notes": [
            "guard-val 从 public-dev 18 条切出，不是 final-heldout",
            "final-heldout 只在 B5-new 上跑了一次",
            "active guards: shipping + task-return-policy + task-product-escalation",
        ],
    }
    out = ROOT / "evals" / "results" / "g13" / "B5_generalization.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload["gates"], ensure_ascii=False, indent=2))
    print("written:", out)


if __name__ == "__main__":
    main()
