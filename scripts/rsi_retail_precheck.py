"""RSI-lite Stage A precheck on the 200-task tau2 retail dev pool.

Compares a degraded seed agent result with a best/upper-bound result, per task
group from the pool manifest, and checks whether enough disjoint groups have
headroom + mineable failure clusters (G-A).

Inputs are tau2-native result JSON files produced by scripts/run_tau2_native.py.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = ROOT / "evals" / "rsi" / "retail_dev_pool_manifest.json"
DEFAULT_BEST = ROOT / "evals" / "results" / "post_final" / "rsi_lite" / "retail_runs" / "best" / "tau2_native_results.json"
DEFAULT_SEED = ROOT / "evals" / "results" / "post_final" / "rsi_lite" / "retail_runs" / "seed" / "tau2_native_results.json"
DEFAULT_OUT = ROOT / "evals" / "results" / "post_final" / "rsi_lite" / "rsi_retail_precheck.json"

WRITE_TOOLS = {
    "return_delivered_order_items",
    "exchange_delivered_order_items",
    "modify_pending_order_items",
    "modify_pending_order_address",
    "cancel_pending_order",
    "modify_user_address",
    "transfer_to_human_agents",
}


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def load_details(path: Path) -> dict[str, dict]:
    d = load_json(path)
    rows = d.get("details", d if isinstance(d, list) else [])
    return {str(r["id"]): r for r in rows}


def is_passed(row: dict | None) -> bool:
    if not row:
        return False
    if row.get("error"):
        return False
    return float(row.get("reward", 0.0) or 0.0) >= 1.0


def classify_fixable_failure(row: dict, write_tools: list[str]) -> str:
    """Coarse failure class for a seed failure that best passes."""
    if row.get("error"):
        return "error"
    checks = row.get("action_checks") or []
    missed = [c.get("name", "") for c in checks if not c.get("matched")]
    missed_writes = sorted({n for n in missed if n in WRITE_TOOLS or n in write_tools})
    if missed_writes:
        return "missing_write:" + ",".join(missed_writes)
    if row.get("db_match") is False:
        if missed:
            return "missing_or_wrong_action:" + ",".join(sorted(set(missed)))
        if row.get("actions_total", 0) > 0:
            return "db_mismatch_after_expected_actions"
        return "db_mismatch"
    rb = row.get("reward_breakdown") or {}
    for k, v in rb.items():
        if "NL_ASSERTION" in str(k) and float(v) < 1.0:
            return "nl_assertion_failed"
    return "other"


def analyze(best_details: dict[str, dict], seed_details: dict[str, dict], manifest: dict, min_group_n: int):
    meta = manifest["task_meta"]
    groups = manifest["groups"]
    pool_ids = list(meta)
    best_missing = [i for i in pool_ids if i not in best_details]
    seed_missing = [i for i in pool_ids if i not in seed_details]
    best_errors = [i for i in pool_ids if best_details.get(i, {}).get("error")]
    seed_errors = [i for i in pool_ids if seed_details.get(i, {}).get("error")]

    group_reports = {}
    for g, info in sorted(groups.items()):
        ids = [i for i in info["task_ids"] if i in meta]
        n = len(ids)
        best_pass = sum(1 for i in ids if is_passed(best_details.get(i)))
        seed_pass = sum(1 for i in ids if is_passed(seed_details.get(i)))
        fixable = [i for i in ids if not is_passed(seed_details.get(i)) and is_passed(best_details.get(i))]
        seed_fail_best_fail = [i for i in ids if not is_passed(seed_details.get(i)) and not is_passed(best_details.get(i))]
        best_rate = best_pass / n if n else 0.0
        seed_rate = seed_pass / n if n else 0.0
        rel_drop = ((best_rate - seed_rate) / best_rate * 100.0) if best_rate else 0.0
        clusters = Counter()
        cluster_ids = defaultdict(list)
        for i in fixable:
            c = classify_fixable_failure(seed_details.get(i, {}), meta.get(i, {}).get("write_tools", []))
            clusters[c] += 1
            cluster_ids[c].append(i)
        max_support = max(clusters.values()) if clusters else 0
        plan_headroom_ok = len(fixable) >= 2 or rel_drop >= 30.0
        inner_loop_supported = len(fixable) >= 2 and max_support >= 2
        eligible = bool(plan_headroom_ok and inner_loop_supported and n >= min_group_n)
        group_reports[g] = {
            "n": n,
            "best_passed": best_pass,
            "seed_passed": seed_pass,
            "best_rate": round(best_rate, 4),
            "seed_rate": round(seed_rate, 4),
            "fixable_failures": len(fixable),
            "fixable_ids": fixable,
            "seed_fail_best_fail": len(seed_fail_best_fail),
            "abs_drop_pp": round((best_rate - seed_rate) * 100.0, 2),
            "rel_drop_pct": round(rel_drop, 2),
            "failure_clusters": dict(sorted(clusters.items(), key=lambda kv: (-kv[1], kv[0]))),
            "cluster_ids": dict(cluster_ids),
            "max_cluster_support": max_support,
            "plan_headroom_ok": plan_headroom_ok,
            "inner_loop_supported": inner_loop_supported,
            "meets_min_group_n": n >= min_group_n,
            "eligible": eligible,
        }

    eligible_groups = [g for g, r in group_reports.items() if r["eligible"]]
    min_groups_needed = 6  # 3 Q_dev + 3 Q_heldout
    decision = "CONTINUE_TO_PREREG" if len(eligible_groups) >= min_groups_needed else "STOP_NO_HEADROOM"
    verdict = {
        "rule": (
            f"need >= {min_groups_needed} disjoint eligible Q groups (3 Q_dev + 3 Q_heldout); "
            f"eligible = n>={min_group_n} AND (fixable>=2 or rel_drop>=30%) AND fixable>=2 AND max failure-cluster support>=2"
        ),
        "needed_disjoint_groups": min_groups_needed,
        "eligible_groups_count": len(eligible_groups),
        "eligible_groups": eligible_groups,
        "decision": decision,
        "next_action": (
            "freeze Q_dev/Q_heldout assignment + prereg, proceed Stage B"
            if decision == "CONTINUE_TO_PREREG"
            else "record negative result, adjust pool/seed or stop"
        ),
        "data_checks": {
            "pool_total": len(pool_ids),
            "best_missing": best_missing,
            "seed_missing": seed_missing,
            "best_errors": best_errors,
            "seed_errors": seed_errors,
        },
    }
    summary_counts = {
        "overall": {
            "best_passed": sum(1 for i in pool_ids if is_passed(best_details.get(i))),
            "seed_passed": sum(1 for i in pool_ids if is_passed(seed_details.get(i))),
            "total": len(pool_ids),
        },
        "groups": {
            g: {
                "n": r["n"],
                "best_passed": r["best_passed"],
                "seed_passed": r["seed_passed"],
                "fixable": r["fixable_failures"],
                "max_cluster_support": r["max_cluster_support"],
                "eligible": r["eligible"],
                "clusters": r["failure_clusters"],
            }
            for g, r in group_reports.items()
        },
    }
    return {
        "stage": "RSI-lite-retail-A-precheck",
        "manifest": {
            "pool_sha256": manifest.get("pool_sha256"),
            "total": manifest.get("total"),
        },
        "summary": summary_counts,
        "groups": group_reports,
        "verdict": verdict,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    ap.add_argument("--best", default=str(DEFAULT_BEST))
    ap.add_argument("--seed", default=str(DEFAULT_SEED))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--min-group-n", type=int, default=8)
    args = ap.parse_args()

    manifest = load_json(Path(args.manifest))
    best = load_details(Path(args.best))
    seed = load_details(Path(args.seed))
    out = analyze(best, seed, manifest, args.min_group_n)
    out["configs"] = {"best_file": args.best, "seed_file": args.seed, "min_group_n": args.min_group_n}
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    o = out["summary"]["overall"]
    print(f"overall best={o['best_passed']}/{o['total']} seed={o['seed_passed']}/{o['total']}")
    for g, r in out["summary"]["groups"].items():
        print(
            f"  {g:<32} n={r['n']:<3} best={r['best_passed']:<3} seed={r['seed_passed']:<3} "
            f"fixable={r['fixable']:<3} max_sup={r['max_cluster_support']:<2} "
            f"eligible={r['eligible']} clusters={r['clusters']}"
        )
    print("verdict:", json.dumps(out["verdict"], ensure_ascii=False, indent=2))
    print("wrote", out_path)


if __name__ == "__main__":
    main()
