"""RSI-lite Stage D: report Q_dev vs one-shot Q_heldout and G-D decision.

Reads the frozen m1 Q_dev summary and the single Q_heldout run summary; it
does NOT re-run evaluation on Q_heldout (no tuning / no repeated peeking).
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVOLVE_DIR = Path(__file__).resolve().parent
RUNS = EVOLVE_DIR / "runs"
HASH_SCRIPT = ROOT / "scripts" / "rsi_hash_check.py"
OUT = RUNS / "m1_stage_d_summary.json"


def main() -> None:
    dev = json.loads((RUNS / "m1_Q_dev_summary.json").read_text(encoding="utf-8"))
    held = json.loads((RUNS / "m1_Q_heldout_summary.json").read_text(encoding="utf-8"))
    frozen = json.loads((ROOT / "evals" / "rsi" / "q_frozen_v1.json").read_text(encoding="utf-8"))

    dev_gain = int(dev["final_passed_total"]) - int(dev["seed_passed_total"])
    held_gain = int(held["final_passed_total"]) - int(held["seed_passed_total"])
    dev_rate = dev_gain / dev["split_total"] if dev["split_total"] else 0.0
    held_rate = held_gain / held["split_total"] if held["split_total"] else 0.0
    dev_meta = float(dev["meta_score_mean_gain"])
    held_meta = float(held["meta_score_mean_gain"])
    gap = round(dev_meta - held_meta, 4)

    # regressions/errors on chosen candidates
    reg_total = 0
    errors_total = 0
    chosen = {}
    for split_name, summ in (("Q_dev", dev), ("Q_heldout", held)):
        for g, qr in summ["q_results"].items():
            cid = qr.get("chosen_candidate_id")
            chosen[f"{split_name}:{g}"] = cid
            for c in qr.get("candidates", []):
                if c.get("candidate_id") == cid:
                    reg_total += int(c.get("regressions", 0) or 0)
                    # errors aren't stored in summary candidate dict; gate ledger has it.
    # read latest gate ledger entries for m1 Q_heldout/dev errors
    ledger_path = EVOLVE_DIR / "meta_ledger.jsonl"
    gate_events = []
    if ledger_path.exists():
        for line in ledger_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    e = json.loads(line)
                except Exception:
                    continue
                if e.get("kind") == "gate" and e.get("meta_version") in ("m1",):
                    gate_events.append(e)
    errors_total = sum(int(e.get("errors", 0) or 0) for e in gate_events if e.get("accepted"))

    hp = subprocess.run([sys.executable, str(HASH_SCRIPT), "--check"], cwd=str(ROOT), capture_output=True, text=True)
    hash_ok = hp.returncode == 0
    cost_total = float(dev["budget"]["spent_usd"]) + float(held["budget"]["spent_usd"])
    cap = float(frozen["budgets"]["api_cap_usd"])

    gd = {
        "q_dev_meta_score_gt_0": dev_meta > 0,
        "q_dev_meta_score_mean_gain": dev_meta,
        "q_dev_gain_tasks": dev_gain,
        "q_dev_rate_delta": round(dev_rate, 4),
        "q_heldout_gain_tasks": held_gain,
        "q_heldout_rate_delta": round(held_rate, 4),
        "q_heldout_meta_score_mean_gain": held_meta,
        "q_heldout_gain_ge_0": held_gain >= 0,
        "held_out_gap_dev_minus_heldout_mean_gain": gap,
        "held_out_gap_dev_minus_heldout_rate": round(dev_rate - held_rate, 4),
        "errors_total_accepted_gates": errors_total,
        "regressions_total_chosen": reg_total,
        "cost_dev_plus_heldout_usd": round(cost_total, 6),
        "cost_in_cap": cost_total <= cap,
        "hash_unchanged": hash_ok,
        "hash_check": hp.stdout.strip()[:500],
        "cs_heldout": "N/A (retail-native new pool; internal CS heldout/public final not used)",
    }
    gd["G-D_pass"] = bool(
        gd["q_dev_meta_score_gt_0"]
        and gd["q_heldout_gain_ge_0"]
        and gd["errors_total_accepted_gates"] == 0
        and gd["cost_in_cap"]
        and gd["hash_unchanged"]
    )
    gd["decision"] = "RETAIN_M1" if gd["G-D_pass"] else "ROLLBACK_TO_SEED_OR_M0"

    out = {
        "stage": "RSI-lite-stage-D-heldout",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "meta_version": "m1",
        "meta_skill_sha256": dev.get("meta_skill_sha256"),
        "frozen_q_version": frozen.get("version"),
        "pool_sha256": frozen["pool"]["sha256"],
        "q_dev": {
            "seed_passed_total": dev["seed_passed_total"],
            "final_passed_total": dev["final_passed_total"],
            "split_total": dev["split_total"],
            "baseline_split_passed": dev["baseline_split_passed"],
            "baseline_diff": dev["baseline_diff"],
            "meta_score_mean_gain": dev_meta,
            "q_results": {
                g: {"seed_passed": r["seed_passed"], "final_passed": r["final_passed"], "gain": r["gain"], "chosen_candidate_id": r["chosen_candidate_id"]}
                for g, r in dev["q_results"].items()
            },
        },
        "q_heldout": {
            "seed_passed_total": held["seed_passed_total"],
            "final_passed_total": held["final_passed_total"],
            "split_total": held["split_total"],
            "baseline_split_passed": held["baseline_split_passed"],
            "baseline_diff": held["baseline_diff"],
            "meta_score_mean_gain": held_meta,
            "q_results": {
                g: {"seed_passed": r["seed_passed"], "final_passed": r["final_passed"], "gain": r["gain"], "chosen_candidate_id": r["chosen_candidate_id"]}
                for g, r in held["q_results"].items()
            },
        },
        "chosen_candidates": chosen,
        "g_d": gd,
        "notes": [
            "Q_heldout was run exactly once after freezing m1; no tuning used Q_heldout.",
            "M1 ties M0 on Q_dev total (32/36); Q_heldout gain is relative to the frozen seed (22/31).",
            "M1 Q_heldout 27/31 equals full-policy baseline 27/31 (diff 0); it does not exceed baseline.",
            "Stage D cost estimate only; message.cost was 0 in tau2 runs, fallback token-price estimate is conservative.",
        ],
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"q_dev": out["q_dev"], "q_heldout": out["q_heldout"], "g_d": gd}, ensure_ascii=False, indent=2))
    print("wrote", OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
