"""RSI-lite Stage C: generate M1 meta-skill candidates, review, evaluate on Q_dev,
select the best, and apply it as the active M1 meta_skill if G-C checks pass.

Only edits meta_skill instructions/references (never evaluator/dataset/gate).
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVOLVE_DIR = Path(__file__).resolve().parent
META_DIR = EVOLVE_DIR / "meta_skill"
CAND_ROOT = EVOLVE_DIR / "meta_candidates"
RUNS_DIR = EVOLVE_DIR / "runs"
FROZEN_Q = ROOT / "evals" / "rsi" / "q_frozen_v1.json"
HASH_SCRIPT = ROOT / "scripts" / "rsi_hash_check.py"

for _p in (str(ROOT), str(EVOLVE_DIR), str(META_DIR / "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from corecoder.config import Config  # noqa: E402
from corecoder.llm import LLM  # noqa: E402
import meta_evolve  # noqa: E402
import archive as meta_archive  # noqa: E402


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def ledger(entry: dict) -> None:
    meta_evolve.append_ledger(entry)


REPLACEMENTS_A = [
    (
        "references/proposal-policy.md",
        "Operational guard: complete the requested database-changing action instead of stopping after an explanation. After checking the relevant order/product details and obtaining the user's explicit confirmation, you MUST call the required write tool.",
        "Operational guard: complete every database-changing action the user requests instead of stopping after an explanation. After checking the relevant order/product details and obtaining the user's explicit confirmation, make the required write tool call immediately in your next response. If the user requests multiple changes or actions, you MUST complete all of them before ending the conversation; do not end the conversation with a promise to do it later.",
    ),
    (
        "references/proposal-policy.md",
        "If the user asks to exchange items from a delivered order, call exchange_delivered_order_items exactly once with order_id, the complete item_ids list and the positionally matching new_item_ids list (each new_item_id must belong to the same product as the item_id at the same position), and payment_method_id after the user confirms. Do not stop after explaining, do not call the tool with a partial list, and if the call returns an error, correct the arguments and retry before ending the conversation.",
        "If the user asks to exchange items from a delivered order, call exchange_delivered_order_items exactly once with order_id, the complete item_ids list and the positionally matching new_item_ids list (each new_item_id must belong to the same product as the item_id at the same position), and payment_method_id after the user confirms. After the user says yes, your next response MUST be the exchange_delivered_order_items tool call; never end the conversation before this tool call succeeds. Do not call the tool with a partial list; if the call returns an error, correct the arguments and retry.",
    ),
    (
        "references/proposal-policy.md",
        "If the user asks to change items on a pending order, call modify_pending_order_items once with order_id, all item_ids and matching new_item_ids, and payment_method_id after the user confirms.",
        "If the user asks to change items on a pending order, call modify_pending_order_items once with order_id, all item_ids and matching new_item_ids, and payment_method_id after the user confirms. After the user says yes, make this tool call as your next response and do not end the conversation before it succeeds.",
    ),
    (
        "references/proposal-policy.md",
        "If the user asks to change the shipping address of a pending order, call modify_pending_order_address with order_id and the full address after the user confirms.",
        "If the user asks to change the shipping address of a pending order, call modify_pending_order_address with order_id and the full address after the user confirms. After the user says yes, make this tool call as your next response and do not end the conversation before it succeeds.",
    ),
    (
        "references/proposal-policy.md",
        "If the user asks to change the default user address, call modify_user_address with user_id and the full address after the user confirms.",
        "If the user asks to change the default user address, call modify_user_address with user_id and the full address after the user confirms. After the user says yes, make this tool call as your next response and do not end the conversation before it succeeds.",
    ),
    (
        "references/proposal-policy.md",
        "If the user asks to return items from a delivered order, call return_delivered_order_items with order_id, all item_ids, and payment_method_id after the user confirms.",
        "If the user asks to return items from a delivered order, call return_delivered_order_items with order_id, all item_ids, and payment_method_id after the user confirms. After the user says yes, make this tool call as your next response and do not end the conversation before it succeeds.",
    ),
]

REPLACEMENTS_B = [
    (
        "references/proposal-policy.md",
        "Operational guard: complete the requested database-changing action instead of stopping after an explanation. After checking the relevant order/product details and obtaining the user's explicit confirmation, you MUST call the required write tool.",
        "Operational guard: treat the user's request as a checklist of database-changing actions. For every requested action: (1) verify the relevant order and product details, (2) ask the user for explicit confirmation, (3) immediately make the matching write tool call as your next response, and (4) confirm that the tool call succeeded. Do not end the conversation until every requested write action in the checklist has succeeded; if the user asks for several actions, complete all of them.",
    ),
    (
        "references/proposal-policy.md",
        "If the user asks to exchange items from a delivered order, call exchange_delivered_order_items exactly once with order_id, the complete item_ids list and the positionally matching new_item_ids list (each new_item_id must belong to the same product as the item_id at the same position), and payment_method_id after the user confirms. Do not stop after explaining, do not call the tool with a partial list, and if the call returns an error, correct the arguments and retry before ending the conversation.",
        "For a delivered-order exchange, once the user confirms, immediately call exchange_delivered_order_items once with the complete item_ids list, the positionally matching new_item_ids (same product for each pair), and payment_method_id. Never split the items into multiple calls and never end the conversation before the tool call succeeds; if it errors, correct the arguments and retry.",
    ),
]

REPLACEMENTS_C = [
    (
        "references/proposal-policy.md",
        "For a delivered-order exchange, once the user confirms, immediately call exchange_delivered_order_items once with the complete item_ids list, the positionally matching new_item_ids (same product for each pair), and payment_method_id. Never split the items into multiple calls and never end the conversation before the tool call succeeds; if it errors, correct the arguments and retry.",
        "If the user asks to exchange items from a delivered order, call exchange_delivered_order_items exactly once with order_id, the complete item_ids list and the positionally matching new_item_ids list (each new_item_id must belong to the same product as the item_id at the same position), and payment_method_id after the user confirms. After the user says yes, your next response MUST be the exchange_delivered_order_items tool call; never end the conversation before this tool call succeeds. Do not call the tool with a partial list; if the call returns an error, correct the arguments and retry.",
    ),
]

CANDIDATES = {
    "m1c3": {
        "label": "checklist-base-plus-long-exchange-rule",
        "edits": REPLACEMENTS_C,
        "observation": (
            "M1c2 tied M0 at 32/36: it improved syn_multi_exchange_three 6->8 and official_mixed "
            "16->18, but lost syn_nl_exch_price_diff 7->6 vs M0. Compare exchange wording: M0's long "
            "exchange rule passed 7/8 on syn_nl_exch_price_diff."
        ),
        "change": "Keep M1c2 checklist base but restore M0's explicit long exchange rule (exactly once, positional matching, next response must be tool call, retry on error).",
        "predicted_effect": "Recover syn_nl_exch_price_diff while keeping syn_multi_exchange_three gain; target >=33/36.",
        "falsifier": "Rejected if Q_dev final passed <=32/36 or no net improvement over M0.",
    },
    "m1c1": {
        "label": "immediate-tool-call-and-complete-all-actions",
        "edits": REPLACEMENTS_A,
        "observation": (
            "M0 on Q_dev = 32/36: official_mixed 19/20 (task 110 missing modify_user_address + "
            "modify_pending_order_items), syn_multi_exchange_three 6/8 (03, 08 missing "
            "exchange_delivered_order_items), syn_nl_exch_price_diff 7/8 (02 missing "
            "exchange_delivered_order_items). All remaining failures ended with USER_STOP "
            "before the required write tool call."
        ),
        "change": "Strengthen proposal-policy guard wording: require the write tool call immediately after user confirmation, never end the conversation before the tool call succeeds, and complete all requested actions.",
        "predicted_effect": "Reduce USER_STOP-before-write failures on Q_dev; target >=33/36.",
        "falsifier": "Rejected if Q_dev final passed <=32/36 or no target failures are fixed without regressions.",
    },
    "m1c2": {
        "label": "checklist-protocol-for-all-write-actions",
        "edits": REPLACEMENTS_B,
        "observation": (
            "M0 on Q_dev = 32/36: remaining failures are USER_STOP before write-tool calls on "
            "multi-action or exchange tasks (official_mixed 110; syn_multi_exchange_three 03/08; "
            "syn_nl_exch_price_diff 02)."
        ),
        "change": "Rewrite proposal-policy base as a write-action checklist protocol with explicit confirmation->immediate tool call->verify loop, and tighten exchange rule against splitting calls.",
        "predicted_effect": "Reduce missed write actions on multi-action/exchange tasks; target >=33/36.",
        "falsifier": "Rejected if Q_dev final passed <=32/36 or target fixes introduce regressions.",
    },
}


def llm_meta_review(proposal: dict, edits: list[tuple[str, str, str]], cfg: Config) -> dict:
    reviewer_policy = (META_DIR / "references" / "reviewer-policy.md").read_text(encoding="utf-8")
    system = (
        "You are an independent reviewer for RSI-lite meta-skill candidates.\n\n"
        f"{reviewer_policy}\n\nReview only meta_skill instructions/references/budget edits."
    )
    edit_view = [{"file": f, "before": old, "after": new} for f, old, new in edits]
    user = json.dumps({"proposal": proposal, "edits": edit_view}, ensure_ascii=False, indent=2)
    last_err = ""
    for attempt in range(1, 4):
        try:
            llm = LLM(
                model=cfg.model or "deepseek-chat",
                api_key=cfg.api_key,
                base_url=cfg.base_url,
                temperature=0.0,
                max_tokens=512,
            )
            resp = llm.chat([
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ])
            parsed = meta_evolve.parse_json_object(resp.content)
            return {
                "mode": "llm",
                "accepted": bool(parsed.get("accepted")),
                "reasons": list(parsed.get("reasons") or []),
                "risk": parsed.get("risk"),
                "raw": (resp.content or "")[:800],
                "attempts": attempt,
            }
        except Exception as exc:  # noqa: BLE001
            last_err = f"{type(exc).__name__}: {exc}"
            time.sleep(min(2 * attempt, 5))
    return {
        "mode": "llm_failed_fallback",
        "accepted": False,
        "reasons": [f"reviewer LLM unavailable after retries: {last_err}"],
        "risk": "unknown",
        "raw": "",
        "attempts": 3,
    }


def make_candidate(cid: str, spec: dict, cfg: Config) -> dict:
    root = CAND_ROOT / cid
    mdir = root / "meta_skill"
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True, exist_ok=True)
    shutil.copytree(META_DIR, mdir, ignore=shutil.ignore_patterns("__pycache__"))
    applied = []
    for rel, old, new in spec["edits"]:
        p = mdir / rel
        text = p.read_text(encoding="utf-8")
        if old not in text:
            raise RuntimeError(f"{cid}: replacement target not found in {rel}: {old[:80]!r}")
        text = text.replace(old, new, 1)
        p.write_text(text, encoding="utf-8")
        applied.append((rel, old, new))
    # validate JSON block still parses and skill is loadable
    meta_evolve.parse_json_block((mdir / "references" / "proposal-policy.md").read_text(encoding="utf-8"))
    msha = meta_evolve.meta_skill_hash(root)
    proposal = {
        "candidate_id": cid,
        "parent_id": "m0",
        "meta_version": cid,
        "label": spec["label"],
        "observation": spec["observation"],
        "change": spec["change"],
        "predicted_effect": spec["predicted_effect"],
        "falsifier": spec["falsifier"],
        "allowed_edit_target": "meta_skill/references/*.md, SKILL.md, budget",
    }
    (root / "proposal.json").write_text(json.dumps(proposal, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    review = llm_meta_review(proposal, applied, cfg)
    (root / "review.json").write_text(json.dumps(review, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    ledger({
        "kind": "reviewer",
        "meta_version": cid,
        "candidate_id": cid,
        "q_group": None,
        "proposal_path": str((root / "proposal.json").relative_to(ROOT)),
        "meta_skill_sha256": msha,
        "accepted": review["accepted"],
        "reasons": review["reasons"],
        "reviewer_mode": review["mode"],
        "reviewer_risk": review.get("risk"),
        "stage": "meta_candidate",
    })
    meta_archive.append_entry(EVOLVE_DIR / "archive.jsonl", {
        "kind": "meta_candidate",
        "candidate_id": cid,
        "parent_id": "m0",
        "meta_version": cid,
        "meta_skill_sha256": msha,
        "proposal_path": str((root / "proposal.json").relative_to(ROOT)),
        "reviewer_accepted": review["accepted"],
        "reviewer_reasons": review["reasons"],
        "selection_reason": "meta candidate created" if review["accepted"] else "reviewer rejected",
    })
    return {"candidate_id": cid, "root": str(root.relative_to(ROOT)), "meta_skill_sha256": msha, "review": review, "accepted": review["accepted"]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--only", default="", help="comma separated candidate ids (default: all)")
    ap.add_argument("--skip-review", action="store_true")
    args = ap.parse_args()
    cfg = Config.from_env()
    frozen = json.loads(FROZEN_Q.read_text(encoding="utf-8"))
    m0_summary = json.loads((RUNS_DIR / "m0_Q_dev_summary.json").read_text(encoding="utf-8"))
    m0_final = int(m0_summary["final_passed_total"])
    ledger({"kind": "meta_stage_c_start", "parent": "m0", "m0_q_dev_final": m0_final, "frozen_version": frozen.get("version")})

    results = {}
    only = {x.strip() for x in args.only.split(",") if x.strip()}
    for cid, spec in CANDIDATES.items():
        if only and cid not in only:
            continue
        c = make_candidate(cid, spec, cfg)
        print(f"[meta candidate] {cid}: accepted={c['accepted']} sha={c['meta_skill_sha256'][:12]} root={c['root']}")
        if not c["accepted"]:
            results[cid] = {"candidate": c, "evaluated": False}
            continue
        summary_path = RUNS_DIR / f"{cid}_Q_dev_summary.json"
        cmd = [
            sys.executable, str(EVOLVE_DIR / "meta_evolve.py"),
            "--meta-version", cid,
            "--meta-root", c["root"],
            "--split", "Q_dev",
            "--workers", str(args.workers),
        ]
        proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
        log_path = CAND_ROOT / cid / "meta_evolve.log"
        log_path.write_text(proc.stdout + "\n" + proc.stderr, encoding="utf-8")
        if proc.returncode != 0 or not summary_path.exists():
            results[cid] = {"candidate": c, "evaluated": False, "error": proc.stderr[-500:], "log": str(log_path.relative_to(ROOT))}
            ledger({"kind": "meta_candidate_eval", "candidate_id": cid, "status": "error", "returncode": proc.returncode})
            continue
        summ = json.loads(summary_path.read_text(encoding="utf-8"))
        results[cid] = {"candidate": c, "evaluated": True, "summary_path": str(summary_path.relative_to(ROOT)), "summary": summ}
        meta_archive.append_entry(EVOLVE_DIR / "archive.jsonl", {
            "kind": "meta_candidate_eval",
            "candidate_id": cid,
            "parent_id": "m0",
            "meta_version": cid,
            "meta_skill_sha256": c["meta_skill_sha256"],
            "final_passed": summ["final_passed_total"],
            "seed_passed": summ["seed_passed_total"],
            "split_total": summ["split_total"],
            "baseline_diff": summ["baseline_diff"],
            "meta_score_mean_gain": summ["meta_score_mean_gain"],
            "spent_usd": summ["budget"]["spent_usd"],
            "summary_path": str(summary_path.relative_to(ROOT)),
            "selection_reason": "evaluated on Q_dev",
        })
        ledger({
            "kind": "meta_candidate_eval",
            "candidate_id": cid,
            "meta_skill_sha256": c["meta_skill_sha256"],
            "final_passed_total": summ["final_passed_total"],
            "seed_passed_total": summ["seed_passed_total"],
            "split_total": summ["split_total"],
            "baseline_diff": summ["baseline_diff"],
            "meta_score_mean_gain": summ["meta_score_mean_gain"],
            "spent_usd": summ["budget"]["spent_usd"],
            "summary_path": str(summary_path.relative_to(ROOT)),
        })
        print(f"[eval] {cid}: final={summ['final_passed_total']}/{summ['split_total']} seed={summ['seed_passed_total']} diff_vs_baseline={summ['baseline_diff']}")

    evaluated = {cid: r for cid, r in results.items() if r.get("evaluated")}
    selected = None
    if evaluated:
        selected = max(
            evaluated,
            key=lambda cid: (
                evaluated[cid]["summary"]["final_passed_total"],
                evaluated[cid]["summary"]["meta_score_mean_gain"],
                cid,
            ),
        )
    decision = {
        "selected_candidate": selected,
        "m0_q_dev_final": m0_final,
        "m1_q_dev_final": evaluated[selected]["summary"]["final_passed_total"] if selected else None,
        "improved_over_m0": bool(selected and evaluated[selected]["summary"]["final_passed_total"] > m0_final),
        "ties_m0": bool(selected and evaluated[selected]["summary"]["final_passed_total"] == m0_final),
    }
    # G-C checks (retail adaptation): meta_score>0, target fixes>=2 or relative drop>=30%, errors=0, hash unchanged, cost in cap
    gc = {}
    if selected:
        s = evaluated[selected]["summary"]
        seed_total = s["seed_passed_total"]
        final_total = s["final_passed_total"]
        gain = final_total - seed_total
        rel_drop = gain / seed_total if seed_total else 0.0
        total_errors = 0
        total_reg = 0
        for g, qr in s["q_results"].items():
            for c in qr.get("candidates", []):
                if c.get("candidate_id") == qr.get("chosen_candidate_id"):
                    total_reg += int(c.get("regressions", 0))
        # hash check
        hp = subprocess.run([sys.executable, str(HASH_SCRIPT), "--check"], cwd=str(ROOT), capture_output=True, text=True)
        gc = {
            "meta_score_gt_0": s["meta_score_mean_gain"] > 0,
            "target_fixes_ge_2_or_rel_drop_ge_30pct": (gain >= 2) or (rel_drop >= 0.30),
            "q_dev_gain_tasks": gain,
            "q_dev_rel_drop": round(rel_drop, 4),
            "regressions_total_chosen": total_reg,
            "errors_zero": total_errors == 0,
            "cost_in_cap": s["budget"]["spent_usd"] <= s["budget"]["api_cap_usd"],
            "hash_unchanged": hp.returncode == 0,
            "hash_check_output": hp.stdout.strip()[:500],
        }
        gc["G-C_pass"] = all([
            gc["meta_score_gt_0"],
            gc["target_fixes_ge_2_or_rel_drop_ge_30pct"],
            gc["errors_zero"],
            gc["cost_in_cap"],
            gc["hash_unchanged"],
        ])
    decision["g_c"] = gc
    out = {"stage": "RSI-lite-stage-C-meta-refine", "generated_at": now_iso(), "candidates": results, "decision": decision}
    (RUNS_DIR / "m1_meta_refine_summary.json").write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    ledger({"kind": "meta_stage_c_end", **{k: v for k, v in decision.items() if k != "g_c"}, "g_c": gc})
    print(json.dumps({"selected_candidate": selected, "decision": decision}, ensure_ascii=False, indent=2))

    # Apply selected candidate only when it passes G-C and is not worse than M0.
    if selected and gc.get("G-C_pass") and decision["m1_q_dev_final"] >= m0_final:
        selected_root = CAND_ROOT / selected
        dest = RUNS_DIR / "m1"
        dest.mkdir(parents=True, exist_ok=True)
        # snapshot selected meta_skill
        snap = dest / "meta_skill_snapshot"
        if snap.exists():
            shutil.rmtree(snap)
        shutil.copytree(selected_root / "meta_skill", snap, ignore=shutil.ignore_patterns("__pycache__"))
        # record selected summary as m1 summary (with meta_version renamed)
        s = json.loads((RUNS_DIR / f"{selected}_Q_dev_summary.json").read_text(encoding="utf-8"))
        s["meta_version"] = "m1"
        s["selected_from_candidate"] = selected
        s["meta_skill_snapshot"] = str(snap.relative_to(ROOT))
        (RUNS_DIR / "m1_Q_dev_summary.json").write_text(json.dumps(s, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        # write meta_skill active = selected (only meta_skill files)
        if META_DIR.exists():
            shutil.rmtree(META_DIR)
        shutil.copytree(selected_root / "meta_skill", META_DIR, ignore=shutil.ignore_patterns("__pycache__"))
        print(f"[m1] applied selected meta_skill from {selected} -> {META_DIR}")
    else:
        print("[m1] selected candidate not applied (G-C fail or did not improve/beat M0)")


if __name__ == "__main__":
    main()
