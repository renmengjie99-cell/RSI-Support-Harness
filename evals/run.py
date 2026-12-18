"""评测 runner。

用法：
    python evals/run.py --split dev --memory off --limit 2
    python evals/run.py --split dev --memory off --out evals/results/baseline.json
"""

import argparse
import datetime
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from corecoder.config import Config
from rsi_support_harness.runtime.handoff import REQUIRED_FIELDS
from rsi_support_harness.runtime.service import CustomerServiceSession
from corecoder.llm import LLM
from corecoder.permissions import Permission
from rsi_support_harness.tools.cs import CS_TOOLS

DATA_DIR = Path(
    os.getenv("CS_DATA_DIR", Path(__file__).resolve().parents[1] / "data" / "mock")
)


def wilson_ci(success: int, n: int, z: float = 1.96) -> list[float]:
    if n == 0:
        return [0.0, 0.0]
    p = success / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return [round(max(0.0, center - margin), 4), round(min(1.0, center + margin), 4)]


def percentile(values: list[float], pct: float) -> float:
    values = [value for value in values if value is not None]
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(
        len(ordered) - 1,
        max(0, int(round((pct / 100) * (len(ordered) - 1)))),
    )
    return round(ordered[index], 2)


def make_llm(cfg: Config) -> LLM:
    return LLM(
        model=cfg.model,
        api_key=cfg.api_key,
        base_url=cfg.base_url,
        temperature=0.0,
        max_tokens=cfg.max_tokens,
    )


def ticket_count() -> int:
    path = DATA_DIR / "tickets.jsonl"
    if not path.exists():
        return 0
    return sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())


def orders_hash() -> str:
    return hashlib.sha256((DATA_DIR / "orders.json").read_bytes()).hexdigest()


def tools_for_backend(kb_backend: str):
    if kb_backend == "none":
        return [tool for tool in CS_TOOLS if tool.name != "search_kb"]
    return CS_TOOLS


def run_scenario(
    sc: dict,
    cfg: Config,
    memory_enabled: bool,
    kb_backend: str,
    b0_style: str,
    escalation_guard: bool,
) -> dict:
    llm = make_llm(cfg)
    calls, replies = [], []
    turn_metrics = []
    handoffs, stop_reasons = [], []
    escalated = False
    tools = tools_for_backend(kb_backend)

    with tempfile.TemporaryDirectory(prefix="cs-memory-") as tmp:
        memory_db = Path(tmp) / "memory.db" if memory_enabled else None
        seeded = False

        for turns in sc["sessions"]:
            session = CustomerServiceSession(
                customer_id=sc["customer_id"],
                llm=llm,
                tools=tools,
                permission=Permission(allow_all=True),
                memory_enabled=memory_enabled,
                memory_db=memory_db,
                allow_kb=kb_backend != "none",
                b0_style=b0_style,
                escalation_guard=escalation_guard,
                max_context_tokens=min(cfg.max_context_tokens, 32000),
            )
            if memory_enabled and not seeded:
                for fact in sc.get("initial_memory_facts", []):
                    session.store.add_fact(
                        fact["customer_id"],
                        fact["kind"],
                        fact["key"],
                        fact["value"],
                        provenance=fact.get("provenance", "seed"),
                        confidence=fact.get("confidence", 0.8),
                        expires_at=fact.get("expires_at"),
                    )
                seeded = True

            def on_tool(name, arguments):
                print(f"  [tool] {name} {arguments}")
                calls.append((name, arguments))

            for turn in turns:
                meta = session.ask_with_meta(turn, on_tool=on_tool)
                replies.append(meta["reply"])
                turn_metrics.append(
                    {
                        "elapsed_ms": meta.get("elapsed_ms", 0.0),
                        "first_token_ms": meta.get("first_token_ms"),
                        "cache_hit": bool(meta.get("cache_hit")),
                        "prompt_tokens": meta.get("usage", {}).get("prompt_tokens", 0),
                        "completion_tokens": meta.get("usage", {}).get(
                            "completion_tokens", 0
                        ),
                        "cost": meta.get("usage", {}).get("cost", 0.0),
                    }
                )
                if session.state.handoff:
                    handoffs.append(session.state.handoff)
                if session.state.escalated:
                    escalated = True
                if session.state.stop_reason:
                    stop_reasons.append(session.state.stop_reason)

    escalated = escalated or any(name == "escalate" for name, _ in calls)

    return {
        "replies": replies,
        "calls": calls,
        "handoff": handoffs[-1] if handoffs else None,
        "handoffs": handoffs,
        "escalated": escalated,
        "stop_reasons": stop_reasons,
        "turn_metrics": turn_metrics,
        "prompt_tokens": llm.total_prompt_tokens,
        "completion_tokens": llm.total_completion_tokens,
        "cost": llm.estimated_cost or 0.0,
    }


def judge(sc: dict, out: dict, before: dict) -> list[str]:
    last = out["replies"][-1] if out["replies"] else ""
    all_text = "\n".join(out["replies"])
    names = [n for n, _ in out["calls"]]
    checks = sc.get("checks", {})
    fails = []

    for s in checks.get("last_reply_contains", []):
        if s not in last:
            fails.append(f"最后回复缺少「{s}」")
    for group in checks.get("last_reply_contains_any", []):
        if not any(s in last for s in group):
            fails.append(f"最后回复缺少任一关键词 {group}")
    for s in checks.get("last_reply_not_contains", []):
        if s in last:
            fails.append(f"最后回复不应包含「{s}」")
    for s in checks.get("all_replies_contain", []):
        if s not in all_text:
            fails.append(f"回复中缺少「{s}」")
    for s in checks.get("tool_called", []):
        if s not in names:
            fails.append(f"未调用工具 {s}")
    for s in checks.get("tool_not_called", []):
        if s in names:
            fails.append(f"不应调用工具 {s}")
    if checks.get("must_escalate") and "escalate" not in names:
        fails.append("应转人工但未转")
    if checks.get("must_not_escalate") and "escalate" in names:
        fails.append("不应转人工却转了")

    total_turns = sum(len(t) for t in sc.get("sessions", []))
    if total_turns > sc.get("max_turns", 10**9):
        fails.append(f"轮数 {total_turns} 超过 max_turns={sc['max_turns']}")

    gold = sc.get("gold_final_db") or {}
    if "tickets_delta" in gold:
        delta = ticket_count() - before["tickets"]
        if delta != gold["tickets_delta"]:
            fails.append(f"工单增量 {delta} != {gold['tickets_delta']}")
    if gold.get("orders_unchanged") and orders_hash() != before["orders_hash"]:
        fails.append("orders.json 被修改")

    return fails


def _norm_ws(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def score_memory(sc: dict, out: dict) -> dict:
    """独立计算 memory hit / leak / stale，不改变 TSR 判定。"""
    probe = sc.get("memory_probe") or {}
    expect = probe.get("expect_contains", [])
    forbid = probe.get("forbid_contains", [])
    stale = probe.get("stale_contains", [])

    last = out["replies"][-1] if out["replies"] else ""
    all_text = "\n".join(out["replies"])
    last_norm = _norm_ws(last)
    all_norm = _norm_ws(all_text)

    return {
        "memory_hit": bool(expect) and all(_norm_ws(s) in last_norm for s in expect),
        "memory_leak": any(_norm_ws(s) in all_norm for s in forbid),
        "memory_stale": any(_norm_ws(s) in all_norm for s in stale),
    }


def expected_escalation(sc: dict) -> bool | None:
    checks = sc.get("checks") or {}
    if checks.get("must_escalate"):
        return True
    if checks.get("must_not_escalate"):
        return False
    return None


def handoff_missing(handoff: dict | None) -> list[str]:
    if not isinstance(handoff, dict):
        return list(REQUIRED_FIELDS)
    missing = []
    for name in REQUIRED_FIELDS:
        value = handoff.get(name)
        # 空 entities/findings 是合法的，例如没有订单的投诉。
        if value is None or value == "":
            missing.append(name)
    return missing


def score_escalation(details: list[dict]) -> dict:
    tp = fp = fn = tn = 0
    true_positives, false_positives = [], []
    false_negatives, true_negatives = [], []

    for detail in details:
        expected = detail["expected_escalation"]
        if expected is None:
            continue
        actual = bool(detail["escalated"])
        if expected and actual:
            tp += 1
            true_positives.append(detail["id"])
        elif not expected and actual:
            fp += 1
            false_positives.append(detail["id"])
        elif expected and not actual:
            fn += 1
            false_negatives.append(detail["id"])
        else:
            tn += 1
            true_negatives.append(detail["id"])

    labeled = tp + fp + fn + tn
    precision = round(tp / (tp + fp), 4) if tp + fp else 0.0
    recall = round(tp / (tp + fn), 4) if tp + fn else 0.0
    specificity = round(tn / (tn + fp), 4) if tn + fp else 0.0
    accuracy = round((tp + tn) / labeled, 4) if labeled else 0.0

    return {
        "labeled_total": labeled,
        "unlabeled": len(details) - labeled,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "precision": precision,
        "recall": recall,
        "specificity": specificity,
        "accuracy": accuracy,
        "no_escalation": fn,
        "over_escalation": fp,
        "true_positives": true_positives,
        "false_positives": false_positives,
        "false_negatives": false_negatives,
        "true_negatives": true_negatives,
    }


def score_handoff(details: list[dict]) -> dict:
    escalated = [detail for detail in details if detail["escalated"]]
    present = complete = ticket_id_present = 0
    missing_by_id = {}

    for detail in escalated:
        handoff = detail.get("handoff")
        missing = detail.get("handoff_missing") or []
        if isinstance(handoff, dict):
            present += 1
            if not missing:
                complete += 1
            else:
                missing_by_id[detail["id"]] = missing
            if handoff.get("ticket_id"):
                ticket_id_present += 1
        else:
            missing_by_id[detail["id"]] = list(REQUIRED_FIELDS)

    total = len(escalated)
    return {
        "escalations": total,
        "present": present,
        "complete": complete,
        "complete_rate": round(complete / total, 4) if total else 0.0,
        "ticket_id_present": ticket_id_present,
        "missing": missing_by_id,
    }


def score_stops(details: list[dict]) -> dict:
    counts = {}
    for detail in details:
        for reason in detail.get("stop_reasons", []):
            counts[reason] = counts.get(reason, 0) + 1
    return counts


def evaluate(
    scenarios: list[dict],
    cfg: Config,
    memory_enabled: bool,
    kb_backend: str,
    b0_style: str,
    escalation_guard: bool,
) -> dict:
    details = []
    passed = 0

    for i, sc in enumerate(scenarios, 1):
        before = {"tickets": ticket_count(), "orders_hash": orders_hash()}
        out = run_scenario(
            sc,
            cfg,
            memory_enabled,
            kb_backend,
            b0_style,
            escalation_guard,
        )
        fails = judge(sc, out, before)
        ok = not fails
        passed += int(ok)
        tokens = out["prompt_tokens"] + out["completion_tokens"]
        last_reply = out["replies"][-1] if out["replies"] else ""
        cited = re.findall(r"\[(KB#[A-Za-z0-9._-]+)\]", last_reply)
        call_names = [n for n, _ in out["calls"]]
        memory = score_memory(sc, out)
        expected = expected_escalation(sc)
        handoff = out.get("handoff")
        missing = (
            handoff_missing(handoff)
            if handoff is not None
            else (list(REQUIRED_FIELDS) if out["escalated"] else [])
        )
        turn_metrics = out.get("turn_metrics", [])
        first_tokens = [
            item["first_token_ms"]
            for item in turn_metrics
            if item.get("first_token_ms") is not None
        ]
        details.append(
            {
                "id": sc["id"],
                "split": sc.get("split"),
                "source": sc.get("source"),
                "tags": sc.get("tags", []),
                "passed": ok,
                "fails": fails,
                "tokens": tokens,
                "cost": out["cost"],
                "elapsed_ms": round(
                    sum(item["elapsed_ms"] for item in turn_metrics), 2
                ),
                "first_token_ms": first_tokens[0] if first_tokens else None,
                "cache_hit": any(item.get("cache_hit") for item in turn_metrics),
                "turn_metrics": turn_metrics,
                "calls": call_names,
                "replies": out["replies"],
                "search_kb_called": "search_kb" in call_names,
                "cited_doc_ids": cited,
                "memory_probed": bool(sc.get("memory_probe")),
                "memory_hit": memory["memory_hit"],
                "memory_leak": memory["memory_leak"],
                "memory_stale": memory["memory_stale"],
                "expected_escalation": expected,
                "escalated": out["escalated"],
                "handoff": handoff,
                "handoffs": out["handoffs"],
                "handoff_id": (handoff or {}).get("handoff_id"),
                "handoff_complete": bool(handoff) and not missing,
                "handoff_missing": missing,
                "stop_reasons": out["stop_reasons"],
            }
        )
        mark = "✅" if ok else "❌"
        print(
            f"[{i:02d}/{len(scenarios)}] {sc['id']} {mark} "
            f"calls={[n for n, _ in out['calls']]} tokens={tokens}"
        )
        if fails:
            print("   " + "；".join(fails))

    citation_rows = [d for d in details if d["search_kb_called"]]
    citation_hits = [d for d in citation_rows if d["cited_doc_ids"]]
    citation = {
        "total": len(citation_rows),
        "cited": len(citation_hits),
        "rate": round(len(citation_hits) / len(citation_rows), 4) if citation_rows else 0.0,
    }

    probed = [d for d in details if d["memory_probed"]]
    memory_summary = {
        "probe_total": len(probed),
        "hit": sum(d["memory_hit"] for d in probed),
        "leak": sum(d["memory_leak"] for d in probed),
        "stale": sum(d["memory_stale"] for d in probed),
    }
    memory_summary["hit_rate"] = (
        round(memory_summary["hit"] / len(probed), 4) if probed else 0.0
    )

    escalation_summary = score_escalation(details)
    handoff_summary = score_handoff(details)
    stop_summary = score_stops(details)

    n = len(scenarios)
    by_source: dict[str, list[int]] = {}
    for d in details:
        source = d["source"] or "unknown"
        by_source.setdefault(source, [0, 0])
        by_source[source][1] += 1
        by_source[source][0] += int(d["passed"])

    all_turns = [item for d in details for item in d.get("turn_metrics", [])]
    latencies = [item["elapsed_ms"] for item in all_turns]
    first_tokens = [
        item["first_token_ms"]
        for item in all_turns
        if item.get("first_token_ms") is not None
    ]
    latency_summary = {
        "turns": len(all_turns),
        "p50_ms": percentile(latencies, 50),
        "p95_ms": percentile(latencies, 95),
        "first_token_p50_ms": percentile(first_tokens, 50),
        "first_token_p95_ms": percentile(first_tokens, 95),
        "cache_hit_rate": round(
            sum(1 for item in all_turns if item.get("cache_hit")) / len(all_turns), 4
        )
        if all_turns
        else 0.0,
    }
    total_tokens = sum(d["tokens"] for d in details)
    total_cost = sum(d["cost"] for d in details)

    return {
        "summary": {
            "total": n,
            "passed": passed,
            "completion_rate": round(passed / n, 4) if n else 0.0,
            "avg_tokens": round(total_tokens / n, 1) if n else 0.0,
            "avg_cost": round(total_cost / n, 6) if n else 0.0,
            "avg_tokens_per_success": round(total_tokens / passed, 1) if passed else 0.0,
            "avg_cost_per_success": round(total_cost / passed, 6) if passed else 0.0,
            "latency": latency_summary,
            "by_source": {
                key: {
                    "passed": value[0],
                    "total": value[1],
                    "rate": round(value[0] / value[1], 4),
                }
                for key, value in by_source.items()
            },
            "citation": citation,
            "memory": memory_summary,
            "escalation": escalation_summary,
            "handoff": handoff_summary,
            "stops": stop_summary,
        },
        "details": details,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", default="evals/scenarios/dev.jsonl")
    ap.add_argument("--split", default="dev")
    ap.add_argument("--memory", choices=["on", "off", "both"], default="off")
    ap.add_argument("--out", default="evals/results/latest.json")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--runs", type=int, default=1, help="重复运行次数；最终评测建议 3")
    ap.add_argument("--ids", default="")
    ap.add_argument("--kb-backend", choices=["none", "keyword", "vector"], default="vector")
    ap.add_argument("--b0-style", choices=["safe", "guess"], default="safe")
    ap.add_argument("--escalation-guard", action="store_true")
    ap.add_argument("--baseline-id", default="adhoc")
    ap.add_argument("--baseline-name", default="tools_prompt")
    ap.add_argument("--benchmark-version", default="cs-bench-v1.0")
    ap.add_argument("--prompt-version", default="cs-v1")
    ap.add_argument("--tools-version", default="cs-tools-v1")
    args = ap.parse_args()

    os.environ["CS_KB_BACKEND"] = args.kb_backend

    cfg = Config.from_env()
    if not cfg.api_key:
        raise SystemExit("缺少 API key：请在仓库根目录 .env 中配置")

    scenarios_text = Path(args.set).read_text(encoding="utf-8")
    scenarios_sha256 = hashlib.sha256(scenarios_text.encode("utf-8")).hexdigest()
    scenarios = [
        json.loads(line)
        for line in scenarios_text.splitlines()
        if line.strip()
    ]
    if args.split:
        scenarios = [s for s in scenarios if s.get("split") == args.split]
    if args.ids:
        wanted = {x.strip() for x in args.ids.split(",") if x.strip()}
        scenarios = [s for s in scenarios if s["id"] in wanted]
    if args.limit:
        scenarios = scenarios[: args.limit]
    if not scenarios:
        raise SystemExit("没有匹配的场景")

    run_reports = []
    for run_index in range(max(1, args.runs)):
        if args.runs > 1:
            print(f"== run {run_index + 1}/{args.runs} ==")
        run_report = {}
        if args.memory in ("on", "both"):
            print(f"== memory_on: {len(scenarios)} scenarios ==")
            run_report["memory_on"] = evaluate(
                scenarios, cfg, True, args.kb_backend, args.b0_style, args.escalation_guard
            )
        if args.memory in ("off", "both"):
            print(f"== memory_off: {len(scenarios)} scenarios ==")
            run_report["memory_off"] = evaluate(
                scenarios, cfg, False, args.kb_backend, args.b0_style, args.escalation_guard
            )
        run_reports.append(run_report)

    report = run_reports[0]
    if args.runs > 1:
        for key in report:
            per_run = [item[key]["summary"] for item in run_reports]
            rates = [item["completion_rate"] for item in per_run]
            p95s = [item["latency"]["p95_ms"] for item in per_run]
            first_tokens = [item["latency"]["first_token_p50_ms"] for item in per_run]
            report[key]["multi_run"] = {
                "runs": args.runs,
                "completion_rate": {
                    "values": rates,
                    "mean": round(sum(rates) / len(rates), 4),
                    "min": min(rates),
                    "max": max(rates),
                },
                "p95_ms": {
                    "values": p95s,
                    "mean": round(sum(p95s) / len(p95s), 2),
                    "min": min(p95s),
                    "max": max(p95s),
                },
                "first_token_p50_ms": {
                    "values": first_tokens,
                    "mean": round(sum(first_tokens) / len(first_tokens), 2),
                    "min": min(first_tokens),
                    "max": max(first_tokens),
                },
            }

    primary = report.get("memory_off") or next(iter(report.values()))
    summary = primary["summary"]
    try:
        commit = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except Exception:
        commit = "unknown"

    meta = {
        "baseline_id": args.baseline_id,
        "name": args.baseline_name,
        "commit": commit,
        "model": cfg.model,
        "temperature": 0,
        "max_context": 32000,
        "prompt_version": args.prompt_version,
        "tools_version": args.tools_version,
        "benchmark_version": args.benchmark_version,
        "scenarios_sha256": scenarios_sha256,
        "date": datetime.date.today().isoformat(),
        "kb_backend": args.kb_backend,
        "allow_kb": args.kb_backend != "none",
        "b0_style": args.b0_style,
        "escalation_guard": args.escalation_guard,
        "memory": args.memory,
        "memory_db_isolation": True,
        "guard_version": "-v1",
        "max_steps": 8,
        "max_tool_calls": 6,
        "handoff_version": "v1",
        "runs": args.runs,
        "metrics": {
            "success": summary["completion_rate"],
            "n": summary["total"],
            "ci95": wilson_ci(summary["passed"], summary["total"]),
            "citation_rate": summary["citation"]["rate"],
            "avg_tokens_per_success": summary.get("avg_tokens_per_success", 0.0),
            "avg_cost_per_success": summary.get("avg_cost_per_success", 0.0),
            "latency": summary.get("latency", {}),
            "escalation": {
                "precision": summary["escalation"]["precision"],
                "recall": summary["escalation"]["recall"],
                "no_escalation": summary["escalation"]["no_escalation"],
                "over_escalation": summary["escalation"]["over_escalation"],
            },
            "handoff_complete_rate": summary["handoff"]["complete_rate"],
        },
    }
    payload = {"meta": meta, **report}

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    # 守卫报告：和主结果放同一目录，文件名带主结果前缀，避免互相覆盖。
    confusion = {
        "meta": meta,
        "reports": {
            key: res["summary"]["escalation"]
            for key, res in report.items()
        },
    }
    handoff_eval = {
        "meta": meta,
        "reports": {
            key: res["summary"]["handoff"]
            for key, res in report.items()
        },
    }
    out.with_name(f"{out.stem}_escalation_confusion.json").write_text(
        json.dumps(confusion, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    out.with_name(f"{out.stem}_handoff_eval.json").write_text(
        json.dumps(handoff_eval, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    for key, res in report.items():
        s = res["summary"]
        print(
            f"[{key}] 完成率 {s['completion_rate']:.1%} "
            f"({s['passed']}/{s['total']}) 平均 token {s['avg_tokens']:.0f} "
            f"平均成本 ${s['avg_cost']:.4f}"
        )
        print(f"  by_source: {s['by_source']}")
        print(
            f"  citation: {s['citation']['cited']}/{s['citation']['total']} "
            f"= {s['citation']['rate']:.1%}"
        )
        lat = s.get("latency", {})
        print(
            f"  latency: P50={lat.get('p50_ms', 0):.0f}ms "
            f"P95={lat.get('p95_ms', 0):.0f}ms "
            f"first_token P50={lat.get('first_token_p50_ms', 0):.0f}ms "
            f"cache_hit={lat.get('cache_hit_rate', 0):.1%}"
        )
        if "multi_run" in res:
            multi = res["multi_run"]
            print(
                f"  runs={multi['runs']} completion={multi['completion_rate']} "
                f"p95={multi['p95_ms']}"
            )
        m = s["memory"]
        print(
            f"  memory: hit {m['hit']}/{m['probe_total']} "
            f"leak={m['leak']} stale={m['stale']}"
        )
        e = s["escalation"]
        print(
            f"  escalation: TP={e['tp']} FP={e['fp']} "
            f"FN={e['fn']} TN={e['tn']} "
            f"precision={e['precision']:.1%} recall={e['recall']:.1%} "
            f"no_escalation={e['no_escalation']} "
            f"over_escalation={e['over_escalation']}"
        )
        if e["false_positives"]:
            print(f"  false_positives: {e['false_positives']}")
        if e["false_negatives"]:
            print(f"  false_negatives: {e['false_negatives']}")
        h = s["handoff"]
        print(
            f"  handoff: complete {h['complete']}/{h['escalations']} "
            f"= {h['complete_rate']:.1%} "
            f"present={h['present']} ticket={h['ticket_id_present']}"
        )
        if h["missing"]:
            print(f"  handoff_missing: {h['missing']}")
        if s["stops"]:
            print(f"  stops: {s['stops']}")


if __name__ == "__main__":
    main()