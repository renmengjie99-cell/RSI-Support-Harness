"""Multi-seed broad-cluster RSI precheck on the 200-task tau2 retail dev pool.

Per RSI-lite plan, q = (s0q, Tq, Bq): each Q group may use one degraded seed
s0q chosen from a small set of *generic* degraded seeds (not task-specific).
Failure clusters are coarse symptom classes suitable for guard proposals:
- missing_write_action: an expected write tool was not called
- db_mismatch_after_actions: write/other actions attempted but DB end state differs
- nl_assertion_failed: DB matched but an NL assertion failed
- error / other

Outputs per-group stats for each seed and a union verdict.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "evals" / "rsi" / "retail_dev_pool_manifest.json"
BEST = ROOT / "evals" / "results" / "post_final" / "rsi_lite" / "retail_runs" / "pool_v2_best" / "tau2_native_results.json"
SEEDS = {
    "generic_policy_seed": ROOT / "evals" / "results" / "post_final" / "rsi_lite" / "retail_runs" / "pool_v2_seed_generic" / "tau2_native_results.json",
    "empty_policy_seed": ROOT / "evals" / "results" / "post_final" / "rsi_lite" / "retail_runs" / "pool_v2_seed_empty" / "tau2_native_results.json",
}
OUT = ROOT / "evals" / "results" / "post_final" / "rsi_lite" / "rsi_retail_union_precheck.json"
WRITE_TOOLS = {
    "return_delivered_order_items",
    "exchange_delivered_order_items",
    "modify_pending_order_items",
    "modify_pending_order_address",
    "cancel_pending_order",
    "modify_user_address",
    "transfer_to_human_agents",
}


def load_details(path: Path) -> dict[str, dict]:
    d = json.loads(path.read_text(encoding="utf-8"))
    return {str(r["id"]): r for r in d["details"]}


def passed(row: dict | None) -> bool:
    return bool(row and not row.get("error") and float(row.get("reward", 0.0) or 0.0) >= 1.0)


def cluster(row: dict, write_tools: list[str]) -> str:
    if row.get("error"):
        return "error"
    checks = row.get("action_checks") or []
    missed = [c.get("name", "") for c in checks if not c.get("matched")]
    missed_writes = sorted({n for n in missed if n in WRITE_TOOLS or n in write_tools})
    if missed_writes:
        return "missing_write_action"
    if row.get("db_match") is False:
        return "db_mismatch_after_actions" if row.get("actions_total", 0) > 0 else "db_mismatch"
    rb = row.get("reward_breakdown") or {}
    for k, v in rb.items():
        if "NL_ASSERTION" in str(k) and float(v) < 1.0:
            return "nl_assertion_failed"
    return "other"


def main() -> None:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    meta = manifest["task_meta"]
    groups = manifest["groups"]
    best = load_details(BEST)
    seeds = {name: load_details(path) for name, path in SEEDS.items()}

    group_reports = {}
    eligible_union = []
    for g, info in sorted(groups.items()):
        ids = [str(i) for i in info["task_ids"]]
        n = len(ids)
        best_pass = sum(1 for i in ids if passed(best.get(i)))
        seed_reports = {}
        for sname, sd in seeds.items():
            seed_pass = sum(1 for i in ids if passed(sd.get(i)))
            fixable = [i for i in ids if not passed(sd.get(i)) and passed(best.get(i))]
            clusters = Counter(cluster(sd.get(i, {}), meta[i].get("write_tools", [])) for i in fixable)
            cluster_ids = defaultdict(list)
            for i in fixable:
                c = cluster(sd.get(i, {}), meta[i].get("write_tools", []))
                cluster_ids[c].append(i)
            rel_drop = ((best_pass / n) - (seed_pass / n)) / (best_pass / n) * 100 if best_pass else 0.0
            max_sup = max(clusters.values()) if clusters else 0
            plan_ok = len(fixable) >= 2 or rel_drop >= 30.0
            eligible = bool(n >= 8 and plan_ok and len(fixable) >= 2 and max_sup >= 2)
            seed_reports[sname] = {
                "seed_passed": seed_pass,
                "seed_rate": round(seed_pass / n, 4) if n else 0,
                "fixable": len(fixable),
                "fixable_ids": fixable,
                "rel_drop_pct": round(rel_drop, 2),
                "clusters": dict(clusters),
                "cluster_ids": dict(cluster_ids),
                "max_cluster_support": max_sup,
                "eligible": eligible,
            }
        eligible_seeds = [s for s, r in seed_reports.items() if r["eligible"]]
        chosen_seed = None
        if eligible_seeds:
            # prefer a dominating seed (best_pass - seed_pass = net headroom), then fixable/support
            chosen_seed = sorted(
                eligible_seeds,
                key=lambda s: (
                    -(best_pass - seed_reports[s]["seed_passed"]),
                    -seed_reports[s]["fixable"],
                    -seed_reports[s]["max_cluster_support"],
                    s,
                ),
            )[0]
            eligible_union.append(g)
        group_reports[g] = {
            "n": n,
            "best_passed": best_pass,
            "seed_reports": seed_reports,
            "eligible_seeds": eligible_seeds,
            "chosen_seed_for_q": chosen_seed,
        }

    # Suggested disjoint split: balance synthetic/official and sizes across sides.
    eligible_union_sorted = sorted(eligible_union)
    # deterministic assignment: alternate sorted eligible groups to balance
    split = {"Q_dev": eligible_union_sorted[0::2], "Q_heldout": eligible_union_sorted[1::2]}
    if len(eligible_union) >= 6 and (len(split["Q_dev"]) < 3 or len(split["Q_heldout"]) < 3):
        split = {"Q_dev": eligible_union_sorted[:3], "Q_heldout": eligible_union_sorted[3:6]}
    verdict = {
        "rule": "q=(s0q,Tq,Bq); each group may pick a generic degraded seed; eligible = n>=8 AND (fixable>=2 or rel_drop>=30%) AND fixable>=2 AND broad failure-class support>=2",
        "needed_disjoint_groups": 6,
        "eligible_groups_count": len(eligible_union),
        "eligible_groups": eligible_union,
        "decision": "CONTINUE_TO_PREREG" if len(eligible_union) >= 6 else "STOP_NO_HEADROOM",
        "suggested_split": split,
        "total_frozen_tasks": sum(group_reports[g]["n"] for g in eligible_union),
        "total_fixable_under_chosen_seed": sum(
            group_reports[g]["seed_reports"][group_reports[g]["chosen_seed_for_q"]]["fixable"]
            for g in eligible_union
            if group_reports[g]["chosen_seed_for_q"]
        ),
    }
    out = {
        "stage": "RSI-lite-retail-A-multiseed-union",
        "manifest": {"pool_sha256": manifest.get("pool_sha256"), "total": manifest.get("total")},
        "best_file": str(BEST.relative_to(ROOT)),
        "seed_files": {k: str(v.relative_to(ROOT)) for k, v in SEEDS.items()},
        "groups": group_reports,
        "verdict": verdict,
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("eligible union:", eligible_union)
    print("verdict:", json.dumps(verdict, ensure_ascii=False, indent=2))
    for g in eligible_union:
        r = group_reports[g]
        s = r["seed_reports"][r["chosen_seed_for_q"]]
        print(f"  {g:<30} n={r['n']:<3} best={r['best_passed']:<3} seed={s['seed_passed']:<3} fixable={s['fixable']} clusters={s['clusters']} chosen={r['chosen_seed_for_q']}")
    print("wrote", OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
