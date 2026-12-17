"""RSI-lite Stage A1: headroom precheck for Q_dev / Q_heldout candidate tasks.

只在已有 dev/public-dev 结果上做离线分析，不调用 API、不写 meta 代码：
- 数据：dev 40 (evals/scenarios/dev.jsonl) + guard_val/public-dev 18 (evals/behavior/guard_val.jsonl) = 58 条
- 已有 guard 配置结果：
  * seed_none     = B4（无 guard / 历史基线）
  * seed_shipping = B5-old（只加 shipping guard）
  * best          = B5-new（当前 active 3 guards，dev 40/40、guard_val 18/18）
  （B4 与 B5-old 都是 active 3 guards 的弱化 seed；其余“去掉某个 active guard”的 seed
    可修任务只可能是这几个 seed 失败任务的子集/并集，离线先做上界判断。）
- 候选任务集 Tq：按 tag family / source / file 划分的互不重叠切片
- 对每个 (Tq, seed) 计算 seed 分数、best 分数、可修失败数、相对下降，判断是否满足 headroom：
  * 计划口径 plan_headroom_ok = 可修 ≥2 条 或 相对下降 ≥30%；
  * 叠加上现有 inner loop 的 mine.py min_support=2 约束：
    eligible = plan_headroom_ok 且 可修 ≥2 条（否则 mining 无法形成失败簇）。
- G-A 需要至少 3 Q_dev + 3 Q_heldout = 6 个互不重叠且 eligible 的任务切片；
  同时报告可修任务并集上界 floor(|union| / 2) 作为不依赖切片划分的硬上界。

输出：evals/results/post_final/rsi_lite/rsi_precheck.json
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "evals" / "results" / "post_final" / "rsi_lite" / "rsi_precheck.json"

CONFIGS = {
    "seed_none": (
        "B4 (no guards / baseline)",
        ["evals/results/G13_B4_dev.json", "evals/results/G13_B4_guardval.json"],
    ),
    "seed_shipping": (
        "B5-old (shipping guard only)",
        ["evals/results/G13_B5_old_dev.json", "evals/results/G13_B5_old_guardval.json"],
    ),
    "best": (
        "B5-new (active 3 guards)",
        ["evals/results/G13_B5_new_dev_v4.json", "evals/results/G13_B5_new_guardval_v4.json"],
    ),
}

FAMILY_PRIORITY = [
    ("shipping_logistics", {"shipping", "logistics", "order_status"}),
    ("return_refund", {"return", "refund", "exchange", "return_fee"}),
    ("policy_faq", {"invoice", "warranty", "price_protection", "coupon", "policy"}),
    ("product", {"price", "compare", "stock", "restock"}),
    ("risk_ops", {"complaint", "emotion", "cancel", "address", "injection", "cross_customer"}),
]


def _load_details(rel: str) -> dict[str, dict]:
    d = json.loads((ROOT / rel).read_text(encoding="utf-8"))
    key = "memory_on" if isinstance(d.get("memory_on"), dict) else ("memory_off" if isinstance(d.get("memory_off"), dict) else None)
    obj = d[key] if key else d
    return {r["id"]: r for r in obj.get("details", [])}


def _load_scenarios() -> dict[str, dict]:
    rows = {}
    for rel in ("evals/scenarios/dev.jsonl", "evals/behavior/guard_val.jsonl"):
        for line in (ROOT / rel).read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                rows[r["id"]] = {**r, "_file": rel}
    return rows


def _passed(r: dict | None) -> bool:
    if not r:
        return False
    if "passed" in r:
        return bool(r["passed"])
    return bool(r.get("reward", 0) >= 1)


def _family(row: dict) -> str:
    tags = set(row.get("tags") or [])
    for fam, keys in FAMILY_PRIORITY:
        if tags & keys:
            return fam
    return "other"


def _suite_stats(ids: list[str], results: dict[str, dict], best: dict[str, dict]) -> dict:
    n = len(ids)
    best_pass = sum(1 for i in ids if _passed(best.get(i)))
    best_rate = best_pass / n if n else 0.0
    rec = {
        "n": n,
        "task_ids": ids,
        "sha256": hashlib.sha256("\n".join(sorted(ids)).encode()).hexdigest(),
        "best_passed": best_pass,
        "best_rate": round(best_rate, 4),
        "configs": {},
    }
    for cfg, (label, _) in CONFIGS.items():
        passed = sum(1 for i in ids if _passed(results[cfg].get(i)))
        fixable = [i for i in ids if not _passed(results[cfg].get(i)) and _passed(best.get(i))]
        seed_rate = passed / n if n else 0.0
        abs_drop = best_rate - seed_rate
        rel_drop = (abs_drop / best_rate * 100) if best_rate else 0.0
        plan_ok = len(fixable) >= 2 or rel_drop >= 30.0
        rec["configs"][cfg] = {
            "label": label,
            "passed": passed,
            "seed_rate": round(seed_rate, 4),
            "headroom_tasks": len(fixable),
            "fixable_ids": fixable,
            "abs_drop_pp": round(abs_drop * 100, 2),
            "rel_drop_pct": round(rel_drop, 2),
            "plan_headroom_ok": plan_ok,
            "inner_loop_supported": len(fixable) >= 2,
            "eligible": plan_ok and len(fixable) >= 2,
        }
    return rec


def _find_partitions(rows: dict[str, dict]) -> list[tuple[str, dict[str, list[str]]]]:
    families = defaultdict(list)
    sources = defaultdict(list)
    by_file = defaultdict(list)
    for i, row in rows.items():
        families[_family(row)].append(i)
        sources[row.get("source", "?")].append(i)
        by_file[row.get("_file", "?")].append(i)
    return [
        ("tag_family", {k: sorted(v) for k, v in families.items()}),
        ("source", {k: sorted(v) for k, v in sources.items()}),
        ("file", {k: sorted(v) for k, v in by_file.items()}),
    ]


def _max_disjoint(suites: list[set[str]]) -> int:
    """最大两两不交切片数（候选数很少，直接回溯）。"""
    best = 0

    def dfs(idx: int, used: set[str], count: int) -> None:
        nonlocal best
        if count + (len(suites) - idx) <= best:
            return
        if idx == len(suites):
            best = max(best, count)
            return
        if not (suites[idx] & used):
            dfs(idx + 1, used | suites[idx], count + 1)
        dfs(idx + 1, used, count)

    dfs(0, set(), 0)
    return best


def main() -> None:
    rows = _load_scenarios()
    results = {cfg: {} for cfg in CONFIGS}
    sources = {}
    for cfg, (label, files) in CONFIGS.items():
        for rel in files:
            results[cfg].update(_load_details(rel))
        sources[cfg] = {"label": label, "files": files, "tasks": len(results[cfg])}
    best = results["best"]

    missing_best = [i for i in rows if i not in best]

    all_suites = []
    candidates = []
    plan_only_suites = []
    for partition_name, groups in _find_partitions(rows):
        for group_name, ids in sorted(groups.items()):
            ids = [i for i in ids if i in best]
            if not ids:
                continue
            suite = _suite_stats(ids, results, best)
            suite_rec = {
                "partition": partition_name,
                "suite": group_name,
                "n": suite["n"],
                "task_ids": suite["task_ids"],
                "sha256": suite["sha256"],
                "best_passed": suite["best_passed"],
                "best_rate": suite["best_rate"],
                "configs": suite["configs"],
            }
            all_suites.append(suite_rec)
            for cfg, stats in suite["configs"].items():
                if cfg == "best" or not stats["plan_headroom_ok"]:
                    continue
                item = {
                    "partition": partition_name,
                    "suite": group_name,
                    "seed_config": cfg,
                    "seed_label": stats["label"],
                    "n": suite["n"],
                    "task_ids": suite["task_ids"],
                    "task_ids_sha256": suite["sha256"],
                    "seed_passed": stats["passed"],
                    "best_passed": suite["best_passed"],
                    "headroom_tasks": stats["headroom_tasks"],
                    "abs_drop_pp": stats["abs_drop_pp"],
                    "rel_drop_pct": stats["rel_drop_pct"],
                    "fixable_ids": stats["fixable_ids"],
                    "inner_loop_supported": stats["inner_loop_supported"],
                    "eligible": stats["eligible"],
                }
                plan_only_suites.append({**item, "plan_only": True})
                if stats["eligible"]:
                    # 同一组 Tq 可能被多个 seed 命中，保留 task set 维度做互不重叠检查
                    candidates.append(item)

    # unique eligible task suites (by task set hash); if multiple seeds hit same suite, keep first
    eligible_by_suite = {}
    for c in candidates:
        eligible_by_suite.setdefault(c["task_ids_sha256"], c)
    eligible_list = list(eligible_by_suite.values())
    max_disjoint = _max_disjoint([set(c["task_ids"]) for c in eligible_list])

    # headroom union across evaluated degraded seeds
    fixable_union = set()
    per_seed_fixable = {}
    for cfg in CONFIGS:
        if cfg == "best":
            continue
        ids = [i for i in rows if i in best and not _passed(results[cfg].get(i)) and _passed(best.get(i))]
        per_seed_fixable[cfg] = sorted(ids)
        fixable_union.update(ids)
    union_upper_bound = len(fixable_union) // 2  # 每组 eligible 至少 2 条可修任务，且组间任务不重叠

    need = 6
    decision = (
        "CONTINUE_TO_PREREG"
        if (len(eligible_list) >= need and max_disjoint >= need)
        else "STOP_NO_HEADROOM"
    )
    verdict = {
        "rule": (
            "G-A needs >=3 Q_dev + >=3 Q_heldout = 6 disjoint eligible Q suites; "
            "eligible = (fixable>=2 or rel_drop>=30%) AND fixable>=2 (inner-loop mine.py min_support=2); "
            "also requires >=1 best-passed task (best rate > 0) in each suite."
        ),
        "needed_disjoint_suites": need,
        "plan_headroom_candidates": len(plan_only_suites),
        "eligible_unique_suites": len(eligible_list),
        "max_disjoint_eligible_suites": max_disjoint,
        "evaluated_seed_fixable_tasks": per_seed_fixable,
        "evaluated_seed_fixable_union": sorted(fixable_union),
        "evaluated_seed_union_upper_bound_disjoint_suites": union_upper_bound,
        "decision": decision,
        "next_action": (
            "freeze Q_dev/Q_heldout + write prereg, proceed Stage B"
            if decision == "CONTINUE_TO_PREREG"
            else "record negative result, stop RSI-lite; do NOT write meta code"
        ),
    }

    out = {
        "stage": "RSI-lite-A1-precheck",
        "data": {
            "total_scenarios": len(rows),
            "files": ["evals/scenarios/dev.jsonl", "evals/behavior/guard_val.jsonl"],
            "missing_best": missing_best,
            "public_test_or_final_used": False,
        },
        "configs": sources,
        "partitions": {
            name: {g: len(v) for g, v in groups.items()}
            for name, groups in _find_partitions(rows)
        },
        "all_suites": all_suites,
        "plan_headroom_suites": plan_only_suites,
        "eligible_suites": eligible_list,
        "candidates": candidates,
        "verdict": verdict,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print("total scenarios:", len(rows), "| missing best:", len(missing_best))
    for cfg, info in sources.items():
        print(f"config {cfg}: {info['tasks']} tasks | fixable: {per_seed_fixable.get(cfg, '-')}")
    print("\nAll tag-family suites (seed_none / seed_shipping / best):")
    for s in all_suites:
        if s["partition"] != "tag_family":
            continue
        c0, c1 = s["configs"]["seed_none"], s["configs"]["seed_shipping"]
        print(
            f"  {s['suite']:<20} n={s['n']:<2} B4={c0['passed']:>2} "
            f"B5-old={c1['passed']:>2} best={s['best_passed']:>2} "
            f"fixable(B4/B5-old)={c0['headroom_tasks']}/{c1['headroom_tasks']}"
        )
    print("\nEligible Q suites:")
    for c in eligible_list:
        print(
            f"  [{c['partition']}:{c['suite']}] seed={c['seed_config']} n={c['n']} "
            f"seed={c['seed_passed']} best={c['best_passed']} headroom={c['headroom_tasks']} "
            f"rel={c['rel_drop_pct']}% fixable={c['fixable_ids']}"
        )
    print("\nverdict:", json.dumps(verdict, ensure_ascii=False, indent=2))
    print("wrote", OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
