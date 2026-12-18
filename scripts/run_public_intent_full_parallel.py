"""Run the frozen public intent full suite in contiguous parallel chunks.

This does not change prompts/model/config; it only partitions queries across
worker processes and merges details back in the original suite order.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUITE = ROOT / "evals" / "public" / "suites" / "scenarios_public_intent_full.jsonl"
OUT_DIR = ROOT / "evals" / "results" / "public" / "benchmarks" / "final_run"
CHUNK_DIR = OUT_DIR / "_intent_chunks"
WORKERS = 8


def _ratio(num: int, den: int) -> float:
    return round(num / den, 4) if den else 0.0


def agg(items: list[dict]) -> dict:
    total = len(items)
    correct_n = sum(item["correct"] for item in items)
    oos = [item for item in items if item["expected_oos"]]
    in_scope = [item for item in items if not item["expected_oos"]]
    return {
        "total": total,
        "correct": correct_n,
        "accuracy": _ratio(correct_n, total),
        "in_scope_total": len(in_scope),
        "in_scope_correct": sum(item["correct"] for item in in_scope),
        "in_scope_accuracy": _ratio(sum(item["correct"] for item in in_scope), len(in_scope)),
        "oos_total": len(oos),
        "oos_rejected": sum(item["predicted_oos"] for item in oos),
        "oos_rejection_accuracy": _ratio(sum(item["predicted_oos"] for item in oos), len(oos)),
        "false_accept_oos": sum(1 for item in oos if not item["predicted_oos"]),
        "false_reject_in_scope": sum(1 for item in in_scope if item["predicted_oos"]),
    }


def main() -> None:
    rows = [json.loads(line) for line in SUITE.read_text(encoding="utf-8").splitlines() if line.strip()]
    total = len(rows)
    sha = hashlib.sha256(SUITE.read_bytes()).hexdigest()
    CHUNK_DIR.mkdir(parents=True, exist_ok=True)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    procs = []
    chunk_paths = []
    for i in range(WORKERS):
        start = total * i // WORKERS
        end = total * (i + 1) // WORKERS
        chunk_path = CHUNK_DIR / f"chunk_{i}.jsonl"
        with chunk_path.open("w", encoding="utf-8") as handle:
            for row in rows[start:end]:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        chunk_paths.append(chunk_path)
        out_path = CHUNK_DIR / f"chunk_{i}_result.json"
        log_path = CHUNK_DIR / f"chunk_{i}.log"
        log_file = log_path.open("w", encoding="utf-8")
        cmd = [
            sys.executable,
            str(ROOT / "scripts" / "run_public_intent.py"),
            "--suite",
            str(chunk_path),
            "--split",
            "",
            "--prompt-variant",
            "baseline",
            "--out",
            str(out_path),
        ]
        procs.append((subprocess.Popen(cmd, cwd=str(ROOT), stdout=log_file, stderr=subprocess.STDOUT), log_file, out_path))

    details = []
    prompt_tokens = 0
    completion_tokens = 0
    cost = 0.0
    for i, (proc, log_file, out_path) in enumerate(procs):
        code = proc.wait()
        log_file.close()
        if code != 0:
            raise SystemExit(f"chunk {i} failed with exit code {code}")
        report = json.loads(out_path.read_text(encoding="utf-8"))
        details.extend(report["details"])
        usage = report.get("usage") or {}
        prompt_tokens += int(usage.get("prompt_tokens") or 0)
        completion_tokens += int(usage.get("completion_tokens") or 0)
        cost += float(usage.get("cost") or 0.0)

    assert len(details) == total
    assert [d["id"] for d in details] == [r.get("id") for r in rows]

    summary = {
        "overall": agg(details),
        "by_source": {
            key: agg(items)
            for key, items in sorted(
                {key: [d for d in details if d["source"] == key] for key in {d["source"] for d in details}}.items()
            )
        },
        "by_language": {
            key: agg(items)
            for key, items in sorted(
                {key: [d for d in details if d["language"] == key] for key in {d["language"] for d in details}}.items()
            )
        },
        "by_split": {
            key: agg(items)
            for key, items in sorted(
                {key: [d for d in details if d["split"] == key] for key in {d["split"] for d in details}}.items()
            )
        },
    }
    result = {
        "meta": {
            "adapter": "zero_shot_intent_classifier",
            "not_agent_tool_eval": True,
            "suite": str(SUITE),
            "suite_sha256": sha,
            "split": "",
            "source": "",
            "limit": 0,
            "sample_mode": "first",
            "prompt_variant": "baseline",
            "model": "deepseek-chat",
            "temperature": 0,
            "parallel_workers": WORKERS,
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "notes": [
                "Intent accuracy only; tools/RAG/memory/escalation are not exercised.",
                "English and Chinese are reported separately.",
                "Full 13,607 suite; parallelized across contiguous chunks with identical frozen config.",
            ],
        },
        "summary": summary,
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "cost": cost,
        },
        "details": details,
    }
    out = OUT_DIR / "public_intent_full.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
