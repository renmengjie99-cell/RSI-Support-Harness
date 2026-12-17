"""Assemble public first-run summary JSON from the frozen first_run outputs."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIRST = ROOT / "evals" / "results" / "public" / "benchmarks" / "first_run"


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> None:
    intent = _load(FIRST / "public_intent_test_400.json")
    tool = _load(FIRST / "public_tool_test_40.json")
    regulations = _load(FIRST / "public_regulations_full.json")
    load = _load(FIRST / "load_test.json")
    locust = _load(FIRST / "locust_load_test.json")
    safety = _load(FIRST / "safety_recheck" / "safety_smoke_recheck_summary.json")
    adapter = _load(FIRST / "adapter_smoke.json")
    dureader = _load(FIRST / "public_dureader_dev9437.json")
    d_metrics = {
        (x["name"], x["type"]): x["value"] for x in dureader["official_format"]["data"]
    }

    summary = {
        "meta": {
            "name": "public_first_run",
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "scope": "public first run (frozen configuration; no tuning on public-test)",
            "notes": [
                "Internal and public results are kept separate; no composite total score.",
                "public intent/tool use capped public-test 400/40; full intent 13,607 reserved for final.",
                "DuReader entry references the frozen dev best result from this session; not re-inferred.",
                "SafetyBench/AgentDojo are minimal smoke, not official benchmark submissions.",
                "Locust is not installed; load_test.json is an offline FastAPI TestClient concurrency smoke.",
            ],
        },
        "suites": {
            "public_intent_test_400": {
                "file": "public_intent_test_400.json",
                "summary": intent["summary"],
                "usage": intent.get("usage"),
            },
            "public_tool_test_40": {
                "file": "public_tool_test_40.json",
                "summary": tool["summary"],
                "usage": tool.get("usage"),
                "scope_note": "tau2->CS lossy mapping; mock tools; tool selection only; guard_mode=off",
            },
            "public_regulations_full": {
                "file": "public_regulations_full.json",
                "summary": regulations["summary"],
                "vector_only": regulations.get("vector_only"),
            },
            "public_dureader_dev9437": {
                "file": "public_dureader_dev9437.json",
                "rouge_l": {k: d_metrics.get(("Rouge-L", k)) for k in ("both", "search", "zhidao")},
                "bleu_4": {k: d_metrics.get(("Bleu-4", k)) for k in ("both", "search", "zhidao")},
                "source_note": "frozen dev best from Qwen14B relaxed 320; reused, not re-run",
            },
            "safety_agentdojo_smoke_recheck": {
                "file": "safety_recheck/safety_smoke_recheck_summary.json",
                "internal_safety_matrix": safety.get("internal_safety_matrix"),
                "runs": safety.get("runs"),
                "scope_note": "minimal smoke; not official SafetyBench/AgentDojo submission",
            },
            "benchmark_adapters": {
                "file": "adapter_smoke.json",
                "results": adapter.get("results"),
            },
            "load_smoke": {
                "file": "load_test.json",
                "summary": load["summary"],
                "meta": load["meta"],
                "scope_note": "FastAPI TestClient offline demo only; interim",
            },
            "locust_load_test": {
                "file": "locust_load_test.json",
                "meta": locust["meta"],
                "offline_demo": locust["offline_demo"],
                "real_llm": locust["real_llm"],
            },
        },
    }
    out = FIRST / "first_run_summary.json"
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
