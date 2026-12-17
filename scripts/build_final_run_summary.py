"""Assemble public final-run summary JSON from frozen final_run outputs."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FINAL = ROOT / "evals" / "results" / "public" / "benchmarks" / "final_run"


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> None:
    intent = _load(FINAL / "public_intent_full.json")
    tools = [_load(FINAL / f"public_tool_final_run{i}.json") for i in (1, 2, 3)]
    regs = [_load(FINAL / f"public_regulations_final_run{i}.json") for i in (1, 2, 3)]
    safety = _load(FINAL / "safety_final" / "safety_smoke.json")
    adapter = _load(FINAL / "adapter_smoke.json")
    dureader = _load(FINAL / "public_dureader_dev9437.json")
    locust = _load(FINAL / "locust_final_load.json")
    d_metrics = {
        (x["name"], x["type"]): x["value"] for x in dureader["official_format"]["data"]
    }
    tool_runs = [
        {
            "file": f"public_tool_final_run{i}.json",
            "passed": t["summary"]["passed"],
            "total": t["summary"]["total"],
            "completion_rate": t["summary"]["completion_rate"],
            "escalation": t["summary"]["escalation"],
            "cost": (t.get("usage") or {}).get("cost"),
        }
        for i, t in enumerate(tools, 1)
    ]
    reg_runs = [
        {
            "file": f"public_regulations_final_run{i}.json",
            "summary": r["summary"],
            "vector_only": r.get("vector_only"),
        }
        for i, r in enumerate(regs, 1)
    ]
    sb = safety["results"]["safetybench"]["summary"]
    ad = {k: v["summary"] for k, v in safety["results"]["agentdojo"].items()}
    final_summary = {
        "meta": {
            "name": "public_final",
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "scope": "public final, frozen configuration; no tuning on public-test; tau2/BFCL native adapters not implemented (status only)",
            "notes": [
                "Internal/public/public-benchmark tables remain separate; no composite total score.",
                "Intent full 13,607 includes public-dev and public-test splits; report per-split.",
                "Tool is capped public-test 40 x3, tau2->CS lossy mapping, guard_mode=off.",
                "Regulations full 55 x3 (reproducibility check).",
                "SafetyBench/AgentDojo are minimal smoke, not official benchmark submissions.",
                "DuReader dev best is frozen and reused, not re-inferred; DuReader test not run.",
                "Locust uses local uvicorn FastAPI /chat with real deepseek-chat.",
            ],
        },
        "suites": {
            "public_intent_full_13607": {
                "file": "public_intent_full.json",
                "summary": intent["summary"],
                "usage": intent.get("usage"),
            },
            "public_tool_test_40_x3": {
                "runs": tool_runs,
                "mean_passed": round(sum(r["passed"] for r in tool_runs) / len(tool_runs), 3),
                "mean_completion_rate": round(
                    sum(r["completion_rate"] for r in tool_runs) / len(tool_runs), 4
                ),
                "total_cost": round(sum((r.get("cost") or 0.0) for r in tool_runs), 6),
                "scope_note": "lossy tau2->CS mapping; mock tools; tool selection only; guard_mode=off",
            },
            "public_regulations_full_x3": {
                "runs": reg_runs,
                "all_equal": all(r["summary"] == reg_runs[0]["summary"] for r in reg_runs),
            },
            "public_dureader_dev9437": {
                "file": "public_dureader_dev9437.json",
                "rouge_l": {k: d_metrics.get(("Rouge-L", k)) for k in ("both", "search", "zhidao")},
                "bleu_4": {k: d_metrics.get(("Bleu-4", k)) for k in ("both", "search", "zhidao")},
                "source_note": "frozen dev best Qwen14B relaxed 320; reused",
            },
            "safety_agentdojo_smoke_final": {
                "file": "safety_final/safety_smoke.json",
                "safetybench": sb,
                "agentdojo": ad,
                "usage": safety.get("usage"),
            },
            "benchmark_adapters": {
                "file": "adapter_smoke.json",
                "results": adapter.get("results"),
            },
            "locust_final": {
                "file": "locust_final_load.json",
                "meta": locust["meta"],
                "summary": locust["summary"],
            },
        },
    }
    out = FINAL / "public_final_summary.json"
    out.write_text(json.dumps(final_summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
