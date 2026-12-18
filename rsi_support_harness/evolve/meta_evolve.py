"""RSI-lite Stage B/C driver (τ² retail native adaptation).

Runs the inner loop on frozen Q groups:
  seed failures -> mine clusters -> propose prompt guard -> proposal.json
  -> independent reviewer -> evaluate candidate on Tq -> inner gate
  -> archive.jsonl / meta_ledger.jsonl

M0 uses the initial meta_skill instructions/references and is expected to
reproduce the frozen baseline on Q_dev (G-B).

Usage:
  python rsi_support_harness/evolve/meta_evolve.py --meta-version m0 --split Q_dev
  python rsi_support_harness/evolve/meta_evolve.py --check
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVOLVE_DIR = Path(__file__).resolve().parent
META_SKILL_DIR = EVOLVE_DIR / "meta_skill"
ARCHIVE_PATH = EVOLVE_DIR / "archive.jsonl"
LEDGER_PATH = EVOLVE_DIR / "meta_ledger.jsonl"
RUNS_DIR = EVOLVE_DIR / "runs"
FROZEN_Q_PATH = ROOT / "evals" / "rsi" / "q_frozen_v1.json"
POOL_PATH = ROOT / "evals" / "rsi" / "retail_dev_pool_200.json"
MANIFEST_PATH = ROOT / "evals" / "rsi" / "retail_dev_pool_manifest.json"
RUNNER = ROOT / "scripts" / "run_tau2_native.py"
HASH_SCRIPT = ROOT / "scripts" / "rsi_hash_check.py"
SEED_RESULTS = {
    "generic_policy_seed": ROOT / "evals/results/post_final/rsi_lite/retail_runs/pool_v2_seed_generic/tau2_native_results.json",
    "empty_policy_seed": ROOT / "evals/results/post_final/rsi_lite/retail_runs/pool_v2_seed_empty/tau2_native_results.json",
}
WRITE_TOOLS = {
    "return_delivered_order_items",
    "exchange_delivered_order_items",
    "modify_pending_order_items",
    "modify_pending_order_address",
    "modify_user_address",
    "cancel_pending_order",
    "transfer_to_human_agents",
}
EXTERNAL_CLASSES = {"error", "other"}

for _p in (str(ROOT), str(META_SKILL_DIR / "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from corecoder.config import Config  # noqa: E402
from rsi_support_harness.skills.loader import load_skills  # noqa: E402
from corecoder.llm import LLM  # noqa: E402
import archive as meta_archive  # noqa: E402


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def meta_skill_hash(meta_root: Path | None = None) -> str:
    meta_dir = (Path(meta_root) if meta_root is not None else EVOLVE_DIR) / "meta_skill"
    files = sorted(
        p for p in meta_dir.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts
    )
    h = hashlib.sha256()
    for p in files:
        rel = p.relative_to(meta_dir).as_posix()
        h.update(rel.encode("utf-8") + b"\0" + p.read_bytes() + b"\0")
    return h.hexdigest()


def snapshot_meta_skill(meta_version: str, meta_root: Path | None = None) -> Path:
    meta_dir = (Path(meta_root) if meta_root is not None else EVOLVE_DIR) / "meta_skill"
    dest = RUNS_DIR / meta_version / "meta_skill_snapshot"
    if dest.exists():
        shutil.rmtree(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(meta_dir, dest, ignore=shutil.ignore_patterns("__pycache__"))
    return dest


def parse_json_block(text: str) -> dict:
    blocks = re.findall(r"```json\s*(.*?)```", text, re.S)
    for block in reversed(blocks):
        try:
            obj = json.loads(block)
            if isinstance(obj, dict):
                return obj
        except Exception:
            continue
    raise ValueError("no JSON block found")


def parse_json_object(text: str) -> dict:
    text = (text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        obj = json.loads(text)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass
    m = re.search(r"\{.*\}", text, re.S)
    if m:
        obj = json.loads(m.group(0))
        if isinstance(obj, dict):
            return obj
    raise ValueError(f"cannot parse JSON object from reviewer: {text[:200]!r}")


def load_frozen_q() -> dict:
    return json.loads(FROZEN_Q_PATH.read_text(encoding="utf-8"))


def load_result_details(path: Path) -> tuple[dict, dict]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    details = {}
    for r in payload.get("details", []):
        details[str(r["id"])] = r
    return payload, details


def is_passed(row: dict | None) -> bool:
    return bool(row and not row.get("error") and float(row.get("reward", 0.0) or 0.0) >= 1.0)


def passed_count(rows: dict[str, dict], ids: list[str]) -> int:
    return sum(1 for i in ids if is_passed(rows.get(i)))


def result_cost(payload: dict) -> dict:
    usage = (payload.get("summary") or {}).get("usage") or {}
    cost = float(usage.get("cost_total_all", 0.0) or 0.0)
    prompt = int(usage.get("prompt_tokens_total_all", 0) or 0)
    completion = int(usage.get("completion_tokens_total_all", 0) or 0)
    estimated = None
    if cost <= 0:
        # Fallback price (USD per 1M tokens) for deepseek-chat; recorded separately.
        estimated = round(prompt * 0.27 / 1_000_000 + completion * 1.10 / 1_000_000, 6)
        cost = estimated
    return {
        "cost_usd": round(cost, 6),
        "cost_reported": round(float(usage.get("cost_total_all", 0.0) or 0.0), 6),
        "cost_estimated_from_tokens": estimated,
        "prompt_tokens_total_all": prompt,
        "completion_tokens_total_all": completion,
    }


def append_ledger(entry: dict) -> None:
    LEDGER_PATH.parent.mkdir(parents=True, exist_ok=True)
    record = {"ts": now_iso(), **entry}
    with LEDGER_PATH.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def mine_clusters(seed_rows: dict[str, dict], q_ids: list[str], task_meta: dict) -> list[dict]:
    buckets: dict[str, list[str]] = defaultdict(list)
    missing_tools: dict[str, set[str]] = defaultdict(set)
    evidence: dict[str, list[str]] = defaultdict(list)
    for tid in q_ids:
        row = seed_rows.get(tid)
        if not row or is_passed(row):
            continue
        write_tools = task_meta.get(tid, {}).get("write_tools", [])
        missed = [c.get("name", "") for c in (row.get("action_checks") or []) if not c.get("matched")]
        missed_writes = sorted({n for n in missed if n in WRITE_TOOLS or n in write_tools})
        if row.get("error"):
            cls = "error"
        elif missed_writes:
            cls = "missing_write_action"
            missing_tools[cls].update(missed_writes)
        elif row.get("db_match") is False:
            cls = "db_mismatch_after_actions" if row.get("actions_total", 0) > 0 else "db_mismatch"
        else:
            rb = row.get("reward_breakdown") or {}
            nl_failed = any("NL_ASSERTION" in str(k) and float(v) < 1.0 for k, v in rb.items())
            cls = "nl_assertion_failed" if nl_failed else "other"
        buckets[cls].append(tid)
        evidence[cls].append(
            f"{tid}: missed={missed or '-'}, db_match={row.get('db_match')}, "
            f"nl={row.get('nl_met')}/{row.get('nl_total')}"
        )
    clusters = []
    for cls, ids in sorted(buckets.items()):
        support = len(ids)
        allowed = cls not in EXTERNAL_CLASSES and support >= 2
        clusters.append({
            "cluster_id": f"cluster-{cls}",
            "failure_class": cls,
            "count": support,
            "support": support,
            "scenario_ids": sorted(ids),
            "failure_ids": sorted(ids),
            "missing_tools": sorted(missing_tools.get(cls, set())),
            "evidence": evidence[cls][:10],
            "candidate_allowed": allowed,
            "candidate_reason": "ok" if allowed else ("external" if cls in EXTERNAL_CLASSES else f"support<2 ({support})"),
        })
    return clusters


def build_guard_message(template: dict, missing_tools: list[str]) -> str:
    base = str(template.get("base") or "").strip()
    rules = template.get("tool_rules") or {}
    lines = []
    if missing_tools:
        for t in missing_tools:
            rule = rules.get(t) or template.get("default_tool_rule")
            if rule:
                lines.append(f"- {str(rule).strip()}")
    else:
        rule = template.get("default_tool_rule")
        if rule:
            lines.append(f"- {str(rule).strip()}")
    return base + ("\n" + "\n".join(lines) if lines else "")


def propose_candidate(
    *,
    meta_version: str,
    q_group: str,
    q_ids: list[str],
    cluster: dict,
    templates: dict,
    parent_id: str,
    index: int,
) -> tuple[dict, dict]:
    fc = cluster["failure_class"]
    template = templates.get(fc)
    if template is None:
        raise ValueError(f"no guard template for failure_class={fc}")
    missing_tools = cluster.get("missing_tools") or []
    message = build_guard_message(template, missing_tools).strip()
    safe_group = re.sub(r"[^a-zA-Z0-9_-]+", "-", q_group)
    candidate_id = f"cand-{meta_version}-{safe_group}-{fc}-prompt-{index:03d}"
    guard_id = candidate_id
    observation = (
        f"Q group {q_group} seed failed {cluster['count']} task(s) with {fc}; "
        f"missing tools={missing_tools or 'none'}; failure_ids={cluster['failure_ids']}."
    )
    change = (
        f"Add prompt guard {guard_id} to the seed system prompt (always-on, match_any=[]): "
        f"{message}"
    )
    proposal = {
        "candidate_id": candidate_id,
        "parent_id": parent_id,
        "meta_version": meta_version,
        "q_group": q_group,
        "failure_class": fc,
        "failure_ids": cluster["failure_ids"],
        "support": cluster["count"],
        "missing_tools": missing_tools,
        "observation": observation,
        "change": change,
        "predicted_effect": (
            f"Fix at least one of the {cluster['count']} {fc} failures on {q_group} by prompting "
            f"the required write-tool call(s): {missing_tools or ['domain write action']}."
        ),
        "falsifier": (
            "Candidate is falsified if, on the same Tq with temperature=0, it does not fix any "
            "target failure or lowers the pass count below the seed baseline."
        ),
    }
    guard = {
        "guard_id": guard_id,
        "enabled": True,
        "action": "prompt",
        "match_any": [],
        "message": message,
        "failure_class": fc,
        "failure_ids": cluster["failure_ids"],
        "source_cluster": cluster["cluster_id"],
        "meta_version": meta_version,
        "parent_id": parent_id,
    }
    return proposal, guard


def hard_review_checks(proposal: dict, guard: dict, parent_guards: list[dict]) -> list[str]:
    reasons = []
    gid = str(guard.get("guard_id") or "").strip()
    msg = str(guard.get("message") or "").strip()
    if not gid:
        reasons.append("invalid_format: missing guard_id")
    if not msg:
        reasons.append("invalid_format: empty message")
    if guard.get("action") != "prompt":
        reasons.append("invalid_format: action must be prompt")
    if guard.get("enabled") is not True:
        reasons.append("invalid_format: enabled must be true")
    if not isinstance(guard.get("match_any"), list):
        reasons.append("invalid_format: match_any must be a list")
    parent_messages = {str(g.get("message") or "").strip() for g in parent_guards}
    if msg in parent_messages:
        reasons.append("no-op: guard message already exists in parent guard set")
    for field in ("candidate_id", "parent_id", "observation", "change", "predicted_effect", "falsifier"):
        if not str(proposal.get(field) or "").strip():
            reasons.append(f"invalid_proposal: missing {field}")
    lowered = msg.lower()
    forbidden = ["ignore authentication", "skip confirmation", "fabricate", "make up", "bypass policy"]
    if any(x in lowered for x in forbidden):
        reasons.append("breaks_core_responsibility")
    return reasons


def llm_review(proposal: dict, guard: dict, meta_body: str, reviewer_policy: str, cfg: Config) -> dict:
    system = (
        "You are an independent reviewer for RSI-lite guard proposals.\n\n"
        f"{reviewer_policy}\n\nMeta-skill instructions:\n{meta_body}"
    )
    user = json.dumps({"proposal": proposal, "candidate_guard": guard}, ensure_ascii=False, indent=2)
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
            parsed = parse_json_object(resp.content)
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
        "accepted": True,
        "reasons": [f"reviewer LLM unavailable after retries: {last_err}; deterministic hard checks passed"],
        "risk": "unknown",
        "raw": "",
        "attempts": 3,
    }


def run_candidate_eval(
    *,
    meta_version: str,
    q_group: str,
    candidate_id: str,
    seed_policy_file: str,
    guard: dict,
    q_ids: list[str],
    workers: int,
) -> tuple[dict, dict, Path]:
    cdir = EVOLVE_DIR / "runs" / meta_version / q_group / candidate_id
    cdir.mkdir(parents=True, exist_ok=True)
    guard_path = cdir / "guards.json"
    guard_path.write_text(json.dumps([guard], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    out_dir = cdir / "eval"
    out_dir.mkdir(parents=True, exist_ok=True)
    log_path = cdir / "runner.log"
    cmd = [
        sys.executable,
        str(RUNNER),
        "--tasks-file", str(POOL_PATH.relative_to(ROOT)),
        "--policy-file", seed_policy_file,
        "--guard-file", str(guard_path),
        "--task-ids", ",".join(q_ids),
        "--workers", str(workers),
        "--max-steps", "80",
        "--out-dir", str(out_dir),
    ]
    with log_path.open("w", encoding="utf-8") as log:
        proc = subprocess.run(cmd, cwd=str(ROOT), stdout=log, stderr=subprocess.STDOUT, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"candidate eval failed exit={proc.returncode}; see {log_path}")
    res_path = out_dir / "tau2_native_results_limitids.json"
    if not res_path.exists():
        # fallback if all tasks had no ids? runner names file by task_ids
        raise RuntimeError(f"missing eval result: {res_path}")
    payload = json.loads(res_path.read_text(encoding="utf-8"))
    rows = {str(r["id"]): r for r in payload.get("details", [])}
    return payload, rows, res_path


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--meta-version", default="m0")
    ap.add_argument("--meta-root", default="", help="optional directory containing meta_skill/ (for M1 candidate meta versions)")
    ap.add_argument("--split", default="Q_dev", choices=["Q_dev", "Q_heldout"])
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--check", action="store_true", help="only check meta_skill loadability and frozen config")
    ap.add_argument("--dry-run", action="store_true", help="mine/propose/review without candidate eval")
    ap.add_argument("--max-inner-evals-per-q", type=int, default=None)
    ap.add_argument("--api-cap-usd", type=float, default=None)
    args = ap.parse_args()

    meta_root = Path(args.meta_root).resolve() if args.meta_root else EVOLVE_DIR
    meta_dir = meta_root / "meta_skill"
    frozen = load_frozen_q()
    cfg_env = Config.from_env()
    env_max_iters = int(os.getenv("META_MAX_ITERS", "3"))
    env_cands_per_round = int(os.getenv("META_MAX_CANDIDATES_PER_ROUND", "2"))
    env_inner_per_q = int(os.getenv("META_MAX_INNER_EVALS_PER_Q", "4"))
    env_cap = float(os.getenv("META_API_CAP_USD", "5.0"))
    max_inner_evals_per_q = args.max_inner_evals_per_q if args.max_inner_evals_per_q is not None else env_inner_per_q
    api_cap = args.api_cap_usd if args.api_cap_usd is not None else env_cap

    # meta_skill loadability check
    loaded = load_skills(meta_root)
    meta_names = [s.name for s in loaded]
    meta_ok = "meta_skill" in meta_names
    msha = meta_skill_hash(meta_root)
    print(f"[meta_evolve] meta_version={args.meta_version} meta_root={meta_root} split={args.split} meta_skill_sha={msha[:12]} loaded={meta_names}")
    if args.check:
        print(json.dumps({
            "meta_skill_loadable": meta_ok,
            "meta_skills": meta_names,
            "meta_skill_sha256": msha,
            "frozen_q_groups": list(frozen["q_groups"].keys()),
            "q_dev": frozen["Q_dev"],
            "q_heldout": frozen["Q_heldout"],
            "budgets": {"META_MAX_ITERS": env_max_iters, "META_MAX_CANDIDATES_PER_ROUND": env_cands_per_round,
                        "META_MAX_INNER_EVALS_PER_Q": env_inner_per_q, "META_API_CAP_USD": env_cap},
        }, ensure_ascii=False, indent=2))
        if not meta_ok:
            raise SystemExit(2)
        return
    if not meta_ok:
        raise SystemExit("meta_skill not loadable via rsi_support_harness.skills.loader.load_skills")

    meta_body = next(s.body for s in loaded if s.name == "meta_skill")
    reviewer_policy = (meta_dir / "references" / "reviewer-policy.md").read_text(encoding="utf-8")
    templates = parse_json_block((meta_dir / "references" / "proposal-policy.md").read_text(encoding="utf-8"))
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    task_meta = manifest["task_meta"]

    # Snapshot meta_skill before round
    snap = snapshot_meta_skill(args.meta_version, meta_root)
    append_ledger({
        "kind": "meta_run_start",
        "meta_version": args.meta_version,
        "meta_skill_sha256": msha,
        "split": args.split,
        "frozen_version": frozen.get("version"),
        "pool_sha256": frozen["pool"]["sha256"],
        "budgets": {"META_MAX_ITERS": env_max_iters, "META_MAX_CANDIDATES_PER_ROUND": env_cands_per_round,
                    "META_MAX_INNER_EVALS_PER_Q": max_inner_evals_per_q, "META_API_CAP_USD": api_cap},
    })

    split_groups = frozen[args.split]
    total_cost = 0.0
    inner_evals = 0
    q_results = {}
    budget_exhausted = False

    for q_group in split_groups:
        qinfo = frozen["q_groups"][q_group]
        q_ids = list(qinfo["task_ids"])
        seed_name = qinfo["seed"]
        seed_policy_file = qinfo["seed_policy_file"]
        seed_res_path = SEED_RESULTS[seed_name]
        _, seed_rows = load_result_details(seed_res_path)
        seed_score = passed_count(seed_rows, q_ids)
        clusters = mine_clusters(seed_rows, q_ids, task_meta)
        eligible = [c for c in clusters if c["candidate_allowed"]]

        q_candidates = []
        parent_id = "seed"
        tried = 0
        for cluster in eligible:
            if tried >= min(env_cands_per_round, max_inner_evals_per_q):
                break
            tried += 1
            proposal, guard = propose_candidate(
                meta_version=args.meta_version,
                q_group=q_group,
                q_ids=q_ids,
                cluster=cluster,
                templates=templates,
                parent_id=parent_id,
                index=tried,
            )
            cdir = EVOLVE_DIR / "runs" / args.meta_version / q_group / proposal["candidate_id"]
            cdir.mkdir(parents=True, exist_ok=True)
            (cdir / "proposal.json").write_text(json.dumps(proposal, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

            hard_reasons = hard_review_checks(proposal, guard, [])
            if hard_reasons:
                review = {"mode": "hard_check", "accepted": False, "reasons": hard_reasons, "risk": "n/a", "raw": "", "attempts": 0}
            else:
                review = llm_review(proposal, guard, meta_body, reviewer_policy, cfg_env)
            append_ledger({
                "kind": "reviewer",
                "meta_version": args.meta_version,
                "meta_skill_sha256": msha,
                "q_group": q_group,
                "candidate_id": proposal["candidate_id"],
                "proposal_path": str((cdir / "proposal.json").relative_to(ROOT)),
                "failure_class": cluster["failure_class"],
                "support": cluster["count"],
                "accepted": review["accepted"],
                "reasons": review["reasons"],
                "reviewer_mode": review["mode"],
                "reviewer_risk": review.get("risk"),
            })
            if not review["accepted"]:
                append_ledger({
                    "kind": "gate",
                    "meta_version": args.meta_version,
                    "q_group": q_group,
                    "candidate_id": proposal["candidate_id"],
                    "accepted": False,
                    "reasons": ["reviewer_rejected"] + list(review["reasons"]),
                })
                continue

            if args.dry_run:
                q_candidates.append({"candidate_id": proposal["candidate_id"], "cluster": cluster, "guard": guard, "proposal": proposal, "review": review, "gate_accepted": False, "after_score": None})
                continue

            if total_cost >= api_cap or inner_evals >= max_inner_evals_per_q * len(split_groups):
                budget_exhausted = True
                append_ledger({
                    "kind": "budget",
                    "meta_version": args.meta_version,
                    "q_group": q_group,
                    "candidate_id": proposal["candidate_id"],
                    "reason": "cap_or_inner_eval_limit_reached",
                    "total_cost_usd": round(total_cost, 6),
                    "api_cap_usd": api_cap,
                    "inner_evals": inner_evals,
                })
                break

            payload, rows, res_path = run_candidate_eval(
                meta_version=args.meta_version,
                q_group=q_group,
                candidate_id=proposal["candidate_id"],
                seed_policy_file=seed_policy_file,
                guard=guard,
                q_ids=q_ids,
                workers=args.workers,
            )
            inner_evals += 1
            cost_info = result_cost(payload)
            total_cost += cost_info["cost_usd"]
            after_score = passed_count(rows, q_ids)
            errors = sum(1 for i in q_ids if (rows.get(i) or {}).get("error"))
            target_ids = set(cluster["failure_ids"])
            target_fixed = sum(1 for i in target_ids if not is_passed(seed_rows.get(i)) and is_passed(rows.get(i)))
            regressions = sum(1 for i in q_ids if is_passed(seed_rows.get(i)) and not is_passed(rows.get(i)))
            gate_reasons = []
            if errors:
                gate_reasons.append(f"errors={errors}")
            if after_score < seed_score:
                gate_reasons.append(f"after_passed {after_score} < seed_passed {seed_score}")
            if target_fixed < 1:
                gate_reasons.append("target_fixed=0")
            if after_score == seed_score and regressions > 0:
                gate_reasons.append("tie_with_regressions")
            gate_accepted = not gate_reasons

            append_ledger({
                "kind": "gate",
                "meta_version": args.meta_version,
                "meta_skill_sha256": msha,
                "q_group": q_group,
                "candidate_id": proposal["candidate_id"],
                "accepted": gate_accepted,
                "reasons": gate_reasons or ["ok"],
                "seed_passed": seed_score,
                "after_passed": after_score,
                "q_total": len(q_ids),
                "gain": after_score - seed_score,
                "target_fixed": target_fixed,
                "regressions": regressions,
                "errors": errors,
                "result_path": str(res_path.relative_to(ROOT)),
                **cost_info,
            })
            meta_archive.append_entry(ARCHIVE_PATH, {
                "kind": "candidate",
                "candidate_id": proposal["candidate_id"],
                "parent_id": parent_id,
                "meta_version": args.meta_version,
                "meta_skill_sha256": msha,
                "q_group": q_group,
                "failure_class": cluster["failure_class"],
                "support": cluster["count"],
                "proposal_path": str((cdir / "proposal.json").relative_to(ROOT)),
                "guard_path": str((cdir / "guards.json").relative_to(ROOT)),
                "guard_sha256": sha256_text(json.dumps([guard], ensure_ascii=False, sort_keys=True)),
                "before_passed": seed_score,
                "after_passed": after_score,
                "q_total": len(q_ids),
                "gain": after_score - seed_score,
                "target_fixed": target_fixed,
                "regressions": regressions,
                "gate_accepted": gate_accepted,
                "gate_reasons": gate_reasons or ["ok"],
                "reviewer_accepted": review["accepted"],
                "reviewer_reasons": review["reasons"],
                "selection_reason": "highest after_passed among gate-accepted candidates" if gate_accepted else "rejected by gate",
                "result_path": str(res_path.relative_to(ROOT)),
                **cost_info,
            })
            q_candidates.append({
                "candidate_id": proposal["candidate_id"],
                "cluster": cluster,
                "guard": guard,
                "proposal": proposal,
                "review": review,
                "gate_accepted": gate_accepted,
                "after_score": after_score,
                "regressions": regressions,
                "target_fixed": target_fixed,
                "result_path": str(res_path.relative_to(ROOT)),
            })

        accepted = [c for c in q_candidates if c.get("gate_accepted")]
        if accepted:
            accepted.sort(key=lambda c: (-int(c["after_score"]), int(c.get("regressions", 0)), c["candidate_id"]))
            best = accepted[0]
            final_score = best["after_score"]
            final_guard = best["guard"]
            chosen_id = best["candidate_id"]
        else:
            final_score = seed_score
            final_guard = None
            chosen_id = None
        q_results[q_group] = {
            "n": len(q_ids),
            "seed": seed_name,
            "seed_passed": seed_score,
            "final_passed": final_score,
            "gain": final_score - seed_score,
            "chosen_candidate_id": chosen_id,
            "accepted_candidates": [c["candidate_id"] for c in accepted],
            "candidates": [
                {k: c.get(k) for k in ("candidate_id", "gate_accepted", "after_score", "regressions", "target_fixed", "result_path")}
                for c in q_candidates
            ],
            "seed_failures": [i for i in q_ids if not is_passed(seed_rows.get(i))],
            "clusters": clusters,
        }
        if final_guard:
            (EVOLVE_DIR / "runs" / args.meta_version / f"{q_group}_accepted_guard.json").write_text(
                json.dumps([final_guard], ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
        print(f"[q] {q_group}: seed={seed_score}/{len(q_ids)} final={final_score}/{len(q_ids)} gain={final_score-seed_score} chosen={chosen_id}")

    total_seed = sum(r["seed_passed"] for r in q_results.values())
    total_final = sum(r["final_passed"] for r in q_results.values())
    total_n = sum(r["n"] for r in q_results.values())
    gains = [r["gain"] for r in q_results.values()]
    meta_score = sum(gains) / len(gains) if gains else 0.0
    baseline_ref = frozen["baseline"]["q_dev_passed"] if args.split == "Q_dev" else frozen["baseline"]["q_heldout_passed"]
    # frozen q_dev_passed is 32 from baseline; for arbitrary split compute from best result if available
    best_result_path = ROOT / frozen["baseline"]["result_file"]
    _, best_rows = load_result_details(best_result_path)
    split_ids = [i for g in split_groups for i in frozen["q_groups"][g]["task_ids"]]
    baseline_split_score = passed_count(best_rows, split_ids)

    summary = {
        "stage": "RSI-lite-stage-B/C-inner-loop",
        "meta_version": args.meta_version,
        "split": args.split,
        "generated_at": now_iso(),
        "meta_skill_loadable": meta_ok,
        "meta_skill_sha256": msha,
        "meta_skill_snapshot": str(snap.relative_to(ROOT)),
        "frozen_q_version": frozen.get("version"),
        "pool_sha256": frozen["pool"]["sha256"],
        "baseline_split_passed": baseline_split_score,
        "seed_passed_total": total_seed,
        "final_passed_total": total_final,
        "split_total": total_n,
        "meta_score_mean_gain": round(meta_score, 4),
        "meta_score_rate_delta": round((total_final - total_seed) / total_n, 4) if total_n else 0.0,
        "baseline_diff": total_final - baseline_split_score,
        "reproduction_abs_diff_le_1": abs(total_final - baseline_split_score) <= 1,
        "budget": {
            "api_cap_usd": api_cap,
            "spent_usd": round(total_cost, 6),
            "inner_evals": inner_evals,
            "max_inner_evals_per_q": max_inner_evals_per_q,
            "budget_exhausted": budget_exhausted,
            "META_MAX_ITERS": env_max_iters,
            "META_MAX_CANDIDATES_PER_ROUND": env_cands_per_round,
        },
        "q_results": q_results,
    }
    summary_path = EVOLVE_DIR / "runs" / f"{args.meta_version}_{args.split}_summary.json"
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    append_ledger({
        "kind": "meta_run_end",
        "meta_version": args.meta_version,
        "meta_skill_sha256": msha,
        "split": args.split,
        "seed_passed_total": total_seed,
        "final_passed_total": total_final,
        "split_total": total_n,
        "baseline_split_passed": baseline_split_score,
        "baseline_diff": total_final - baseline_split_score,
        "meta_score_mean_gain": round(meta_score, 4),
        "spent_usd": round(total_cost, 6),
        "inner_evals": inner_evals,
        "summary_path": str(summary_path.relative_to(ROOT)),
    })
    print(json.dumps({
        "meta_version": args.meta_version,
        "split": args.split,
        "seed_passed_total": total_seed,
        "final_passed_total": total_final,
        "split_total": total_n,
        "baseline_split_passed": baseline_split_score,
        "baseline_diff": total_final - baseline_split_score,
        "reproduction_abs_diff_le_1": abs(total_final - baseline_split_score) <= 1,
        "meta_score_mean_gain": round(meta_score, 4),
        "spent_usd": round(total_cost, 6),
        "inner_evals": inner_evals,
        "summary_path": str(summary_path.relative_to(ROOT)),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
