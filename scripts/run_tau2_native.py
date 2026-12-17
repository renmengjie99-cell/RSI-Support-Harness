"""Native tau2-bench retail adapter (retail domain, task-level evaluation).

This uses tau2's own retail task set, policy, database, tools, environment,
half-duplex orchestrator, user simulator, and evaluator. It does NOT map tasks
to the four CoreCoder CS tools.

Prerequisites:
- tau2 source extracted at public_data/raw/tau2/tau2-bench-main/src
- tau2 runtime deps available; set TAU2_DEPS to a directory containing them
  (defaults to %TEMP%/tau2deps, used in this experiment).

Run:
  python scripts/run_tau2_native.py --limit 10 --workers 2
  python scripts/run_tau2_native.py --workers 4
"""

from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TAU2_SRC = ROOT / "public_data" / "raw" / "tau2" / "tau2-bench-main" / "src"
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
DEFAULT_DEPS = Path(os.environ.get("TEMP", os.environ.get("TMP", "."))) / "tau2deps"
TAU2_DEPS = Path(os.environ.get("TAU2_DEPS", str(DEFAULT_DEPS)))
for path in (str(TAU2_DEPS), str(TAU2_SRC)):
    if path not in sys.path:
        sys.path.insert(0, path)

import tau2  # noqa: E402
import tau2.evaluator.evaluator_nl_assertions as nle  # noqa: E402
from loguru import logger  # noqa: E402
from tau2.agent.llm_agent import LLMAgent  # noqa: E402
from tau2.data_model.message import AssistantMessage, UserMessage  # noqa: E402
from tau2.data_model.tasks import Task  # noqa: E402
from tau2.data_model.semantic_communication import (  # noqa: E402
    CommunicateScorer,
    CommunicateScoring,
    SemanticCommunicateSettings,
)
from tau2.evaluator.evaluator import EvaluationType  # noqa: E402
from tau2.orchestrator.orchestrator import Orchestrator  # noqa: E402
from tau2.runner.simulation import run_simulation  # noqa: E402
from tau2.user.user_simulator import UserSimulator  # noqa: E402

MODEL = "deepseek/deepseek-chat"
NL_JUDGE_MODEL = "deepseek/deepseek-chat"
for name in ("tau2", "tau2.orchestrator", "tau2.user", "tau2.agent", "tau2.environment", "tau2.runner", "tau2.evaluator"):
    try:
        logger.disable(name)
    except Exception:
        pass

# Use the same available DeepSeek model for the NL assertion judge instead of
# the benchmark's default OpenAI judge; document this non-official judge choice.
nle.DEFAULT_LLM_NL_ASSERTIONS = NL_JUDGE_MODEL
nle.DEFAULT_LLM_NL_ASSERTIONS_ARGS = {"temperature": 0.0}
# communicate_info semantic judge: use the same available DeepSeek model instead of default gpt-5.5
COMMUNICATE_SCORING = CommunicateScoring(
    scorer=CommunicateScorer.SEMANTIC,
    judge=SemanticCommunicateSettings(model=MODEL, model_args={"temperature": 0.0}),
)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--domain", default="retail")
    ap.add_argument("--split-filter", default="", help="comma separated tau2 split names, e.g. train or train,test")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--task-ids", default="")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--max-steps", type=int, default=100)
    ap.add_argument("--out-dir", default="")
    ap.add_argument("--tasks-file", default="", help="optional JSON list of tau2 Task objects (e.g. RSI dev pool)")
    ap.add_argument("--policy-file", default="", help="optional policy text override (for degraded-seed runs)")
    ap.add_argument("--guard-file", default="", help="optional JSON list of guard prompt dicts for retail GuardPromptLLMAgent")
    ap.add_argument("--agent-mode", choices=["baseline", "all_skills", "route", "lean"], default="baseline")
    args = ap.parse_args()

    RouteSkillLLMAgent = None
    LeanSkillLLMAgent = None
    if args.agent_mode == "lean":
        from tau2_lean_agent import LeanSkillLLMAgent  # noqa: F401
    elif args.agent_mode != "baseline":
        from tau2_ma_agents import RouteSkillLLMAgent  # noqa: F401

    env_mod = importlib.import_module(f"tau2.domains.{args.domain}.environment")
    get_environment = env_mod.get_environment
    get_tasks = env_mod.get_tasks
    get_tasks_split = env_mod.get_tasks_split

    default_out = (
        "evals/results/public/benchmarks/tau2_native"
        if args.domain == "retail"
        else f"evals/results/public/benchmarks/tau2_native_{args.domain}"
    )
    out_dir = ROOT / (args.out_dir or default_out)
    out_dir.mkdir(parents=True, exist_ok=True)
    split = get_tasks_split()
    train_ids = set(split.get("train", []))
    test_ids = set(split.get("test", []))
    custom_task_path = None
    if args.tasks_file:
        p = Path(args.tasks_file)
        if not p.is_absolute():
            p = ROOT / p
        raw_tasks = json.loads(p.read_text(encoding="utf-8"))
        all_tasks = [Task.model_validate(x) for x in raw_tasks]
        custom_task_path = p
        try:
            task_source = f"{p.relative_to(ROOT)} (custom tasks file)"
        except ValueError:
            task_source = str(p)
    else:
        all_tasks = get_tasks("base")
        task_source = f"tau2-bench-main/data/tau2/domains/{args.domain}/tasks.json (base, tasks with actions)"
    action_tasks = [t for t in all_tasks if t.evaluation_criteria and t.evaluation_criteria.actions]
    if args.split_filter and not args.tasks_file:
        allowed = set()
        for name in args.split_filter.split(","):
            allowed |= set(split.get(name.strip(), []))
        action_tasks = [t for t in action_tasks if t.id in allowed]
    if args.task_ids:
        wanted = {x.strip() for x in args.task_ids.split(",") if x.strip()}
        action_tasks = [t for t in action_tasks if t.id in wanted]
    if args.limit > 0:
        action_tasks = action_tasks[: args.limit]

    policy_text = None
    policy_file_meta = ""
    if args.policy_file:
        pp = Path(args.policy_file)
        if not pp.is_absolute():
            pp = ROOT / pp
        policy_text = pp.read_text(encoding="utf-8")
        try:
            policy_file_meta = str(pp.relative_to(ROOT))
        except ValueError:
            policy_file_meta = str(pp)

    guards = []
    guard_file_meta = ""
    guard_sha256 = ""
    if args.guard_file:
        gp = Path(args.guard_file)
        if not gp.is_absolute():
            gp = ROOT / gp
        guard_bytes = gp.read_bytes()
        guard_sha256 = hashlib.sha256(guard_bytes).hexdigest()
        guards = json.loads(guard_bytes.decode("utf-8"))
        if not isinstance(guards, list):
            raise SystemExit("--guard-file must contain a JSON list")
        try:
            guard_file_meta = str(gp.relative_to(ROOT))
        except ValueError:
            guard_file_meta = str(gp)

    def split_label(task) -> str:
        if args.tasks_file:
            if task.id in train_ids:
                return "rsi-train"
            if task.id in test_ids:
                return "rsi-test"
            return "rsi-synthetic"
        return "public-dev" if task.id in train_ids else ("public-test" if task.id in test_ids else "other")

    def run_task(task):
        t0 = time.time()
        result = {
            "id": task.id,
            "split": split_label(task),
            "expected_action_count": len(task.evaluation_criteria.actions or []),
            "nl_assertion_count": len(task.evaluation_criteria.nl_assertions or []),
        }
        try:
            env = get_environment(policy=policy_text) if policy_text is not None else get_environment()
            if args.agent_mode == "baseline":
                if guards:
                    from tau2_guard_agent import GuardPromptLLMAgent

                    agent = GuardPromptLLMAgent(
                        tools=env.get_tools(),
                        domain_policy=env.get_policy(),
                        llm=MODEL,
                        guards=guards,
                        llm_args={"temperature": 0.0},
                    )
                else:
                    agent = LLMAgent(
                        tools=env.get_tools(),
                        domain_policy=env.get_policy(),
                        llm=MODEL,
                        llm_args={"temperature": 0.0},
                    )
            elif args.agent_mode == "lean":
                agent = LeanSkillLLMAgent(
                    tools=env.get_tools(),
                    domain_policy=env.get_policy(),
                    llm=MODEL,
                    llm_args={"temperature": 0.0},
                    domain=args.domain,
                    router_llm=MODEL,
                )
            else:
                agent = RouteSkillLLMAgent(
                    tools=env.get_tools(),
                    domain_policy=env.get_policy(),
                    llm=MODEL,
                    llm_args={"temperature": 0.0},
                    domain=args.domain,
                    mode=args.agent_mode,
                    router_llm=MODEL,
                )
            try:
                user_tools = env.get_user_tools(include=getattr(task, "user_tools", None))
            except Exception:
                user_tools = None
            user = UserSimulator(
                llm=MODEL,
                instructions=str(task.user_scenario),
                tools=user_tools or None,
                llm_args={"temperature": 0.0},
            )
            orchestrator = Orchestrator(
                domain=args.domain,
                agent=agent,
                user=user,
                environment=env,
                task=task,
                max_steps=args.max_steps,
                seed=300,
            )
            sim = run_simulation(
                orchestrator,
                evaluation_type=EvaluationType.ALL,
                communicate_scoring=COMMUNICATE_SCORING,
            )
            ri = sim.reward_info
            action_checks = []
            for check in (ri.action_checks or []):
                action_checks.append(
                    {
                        "name": getattr(check.action, "name", ""),
                        "action_id": getattr(check.action, "action_id", ""),
                        "matched": bool(check.action_match),
                    }
                )
            nl_checks = [
                {"assertion": c.nl_assertion, "met": bool(c.met)}
                for c in (ri.nl_assertions or [])
            ]
            msgs = sim.messages or []
            usage_all = {"prompt_tokens": 0, "completion_tokens": 0}
            usage_agent = {"prompt_tokens": 0, "completion_tokens": 0}
            usage_user = {"prompt_tokens": 0, "completion_tokens": 0}
            cost_agent = 0.0
            cost_user = 0.0
            for msg in msgs:
                u = getattr(msg, "usage", None)
                if u:
                    for key in ("prompt_tokens", "completion_tokens"):
                        val = int(u.get(key, 0) or 0)
                        usage_all[key] += val
                        if isinstance(msg, AssistantMessage):
                            usage_agent[key] += val
                        elif isinstance(msg, UserMessage):
                            usage_user[key] += val
                c = getattr(msg, "cost", None)
                if c:
                    if isinstance(msg, AssistantMessage):
                        cost_agent += float(c)
                    elif isinstance(msg, UserMessage):
                        cost_user += float(c)
            result.update(
                {
                    "error": "",
                    "reward": float(ri.reward) if ri.reward is not None else 0.0,
                    "reward_breakdown": {str(k): float(v) for k, v in (ri.reward_breakdown or {}).items()},
                    "db_match": bool(ri.db_check.db_match) if ri.db_check is not None else None,
                    "db_reward": float(ri.db_check.db_reward) if ri.db_check is not None else None,
                    "action_checks": action_checks,
                    "actions_matched": sum(1 for c in action_checks if c["matched"]),
                    "actions_total": len(action_checks),
                    "nl_assertions": nl_checks,
                    "nl_met": sum(1 for c in nl_checks if c["met"]),
                    "nl_total": len(nl_checks),
                    "termination_reason": str(sim.termination_reason),
                    "message_count": len(msgs),
                    "elapsed_s": round(time.time() - t0, 2),
                    "usage_all": usage_all,
                    "usage_agent": usage_agent,
                    "usage_user": usage_user,
                    "cost_agent": round(cost_agent, 8),
                    "cost_user": round(cost_user, 8),
                    "cost_all": round(cost_agent + cost_user, 8),
                    "route_used": getattr(agent, "route_used", None),
                    "route_source": getattr(agent, "route_source", ""),
                    "router_error": getattr(agent, "router_error", ""),
                    "router_elapsed_ms": getattr(agent, "router_elapsed_ms", 0.0),
                    "lean_policy_used": getattr(agent, "lean_policy_used", None),
                    "guards_used": getattr(agent, "guards_used", []),
                }
            )
        except Exception as exc:  # noqa: BLE001
            result.update(
                {
                    "error": f"{type(exc).__name__}: {exc}",
                    "reward": 0.0,
                    "elapsed_s": round(time.time() - t0, 2),
                }
            )
        return result

    started = time.perf_counter()
    results = []
    if args.workers <= 1:
        for i, task in enumerate(action_tasks, 1):
            r = run_task(task)
            results.append(r)
            print(f"[tau2 native {i}/{len(action_tasks)}] task={r['id']} reward={r['reward']} error={r.get('error')}", flush=True)
    else:
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures = {pool.submit(run_task, task): task.id for task in action_tasks}
            done = 0
            for future in as_completed(futures):
                r = future.result()
                results.append(r)
                done += 1
                print(f"[tau2 native {done}/{len(action_tasks)}] task={r['id']} reward={r['reward']} error={r.get('error')}", flush=True)
        order = {t.id: i for i, t in enumerate(action_tasks)}
        results.sort(key=lambda r: order.get(r["id"], 10**9))

    total = len(results)
    success = sum(1 for r in results if r.get("reward", 0) >= 1.0)
    errors = [r for r in results if r.get("error")]
    by_split = {}
    for s in sorted({r.get("split") for r in results}):
        items = [r for r in results if r.get("split") == s]
        by_split[s] = {
            "total": len(items),
            "success": sum(1 for r in items if r.get("reward", 0) >= 1.0),
            "reward_mean": round(sum(r.get("reward", 0) for r in items) / len(items), 4) if items else 0.0,
        }
    db_match = sum(1 for r in results if r.get("db_match"))
    action_tasks_ok = sum(1 for r in results if r.get("actions_total") and r.get("actions_matched") == r.get("actions_total"))
    nl_tasks = [r for r in results if r.get("nl_total")]
    nl_ok = sum(1 for r in nl_tasks if r.get("nl_met") == r.get("nl_total"))
    route_usage = {}
    for r in results:
        if r.get("route_used"):
            route_usage[r["route_used"]] = route_usage.get(r["route_used"], 0) + 1

    def _sum_usage(rows, which="usage_all"):
        p = sum(int((r.get(which) or {}).get("prompt_tokens", 0) or 0) for r in rows)
        c = sum(int((r.get(which) or {}).get("completion_tokens", 0) or 0) for r in rows)
        return p, c

    def _sum_cost(rows, key):
        return round(sum(float(r.get(key, 0.0) or 0.0) for r in rows), 8)

    p_all, c_all = _sum_usage(results, "usage_all")
    p_agent, c_agent = _sum_usage(results, "usage_agent")
    p_user, c_user = _sum_usage(results, "usage_user")
    cost_all = _sum_cost(results, "cost_all")
    cost_agent_total = _sum_cost(results, "cost_agent")
    cost_user_total = _sum_cost(results, "cost_user")
    measured = [r for r in results if r.get("usage_all")]
    n_measured = len(measured)
    usage_summary = {
        "tasks_with_usage": n_measured,
        "prompt_tokens_total_all": p_all,
        "completion_tokens_total_all": c_all,
        "prompt_tokens_total_agent": p_agent,
        "completion_tokens_total_agent": c_agent,
        "prompt_tokens_total_user": p_user,
        "completion_tokens_total_user": c_user,
        "cost_total_all": cost_all,
        "cost_total_agent": cost_agent_total,
        "cost_total_user": cost_user_total,
        "avg_prompt_tokens_per_task_all": round(p_all / n_measured, 1) if n_measured else 0.0,
        "avg_completion_tokens_per_task_all": round(c_all / n_measured, 1) if n_measured else 0.0,
        "avg_cost_per_task_all": round(cost_all / n_measured, 8) if n_measured else 0.0,
        "avg_prompt_tokens_per_task_agent": round(p_agent / n_measured, 1) if n_measured else 0.0,
        "avg_cost_per_task_agent": round(cost_agent_total / n_measured, 8) if n_measured else 0.0,
        "cost_per_success_all": round(cost_all / success, 8) if success else 0.0,
        "prompt_tokens_per_success_all": round(p_all / success, 1) if success else 0.0,
    }
    meta = {
        "adapter": f"tau2_native_{args.domain}_half_duplex",
        "domain": args.domain,
        "agent_mode": args.agent_mode,
        "task_source": task_source,
        "tasks_file": str(custom_task_path.relative_to(ROOT)) if custom_task_path is not None and custom_task_path.is_relative_to(ROOT) else str(custom_task_path or ""),
        "policy_file": policy_file_meta,
        "policy_sha256": hashlib.sha256(policy_text.encode("utf-8")).hexdigest() if policy_text is not None else "",
        "policy_chars": len(policy_text) if policy_text is not None else None,
        "guard_file": guard_file_meta,
        "guard_sha256": guard_sha256,
        "guard_count": len(guards),
        "agent_llm": MODEL,
        "user_llm": MODEL,
        "temperature": 0,
        "nl_judge_model": NL_JUDGE_MODEL,
        "communicate_judge_model": MODEL,
        "max_steps": args.max_steps,
        "workers": args.workers,
        "split_filter": args.split_filter,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "notes": [
            "Uses tau2 native domain policy, DB, tools, environment, orchestrator, and evaluator.",
            "Agent and user simulator both use deepseek/deepseek-chat temperature=0.",
            "NL assertion and communicate_info semantic judges use deepseek/deepseek-chat (non-official judge choice).",
            "Usage accounting sums per-message usage/cost in sim.messages (agent + user simulator); evaluator judge calls are not included.",
        ],
    }
    if args.agent_mode != "baseline":
        try:
            from tau2_route_skills import skills_hash

            meta["route_skills_hash"] = skills_hash()
        except Exception:
            pass
    if args.agent_mode == "lean":
        try:
            from tau2_trimmed_policies import policy_hashes

            meta["trimmed_policy_hashes"] = policy_hashes()
        except Exception:
            pass
    summary = {
        "meta": meta,
        "summary": {
            "total": total,
            "success_reward_1": success,
            "success_rate": round(success / total, 4) if total else 0.0,
            "error_count": len(errors),
            "db_match_count": db_match,
            "all_actions_matched_count": action_tasks_ok,
            "nl_assertion_tasks": len(nl_tasks),
            "nl_assertions_all_met_count": nl_ok,
            "by_split": by_split,
            "route_usage": route_usage,
            "usage": usage_summary,
            "wall_seconds": round(time.perf_counter() - started, 2),
        },
        "details": results,
    }
    out_file = out_dir / ("tau2_native_results.json" if not args.limit and not args.task_ids else f"tau2_native_results_limit{args.limit or 'ids'}.json")
    out_file.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if out_file.name == "tau2_native_results.json":
        (out_dir / "summary.json").write_text(json.dumps(summary["summary"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    elif args.limit == 10 and not args.task_ids:
        (out_dir / "summary_limit10.json").write_text(json.dumps(summary["summary"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary["summary"], ensure_ascii=False, indent=2))
    print(f"wrote {out_file}")


if __name__ == "__main__":
    main()
