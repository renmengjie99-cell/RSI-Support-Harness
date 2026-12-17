"""τ²/BFCL adapter smoke（不调用模型）。

τ² 已有公开数据 → 校验 10 条 schema。
BFCL 未下载 → 明确标 pending，不伪造。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path


def _load(path: Path) -> list[dict]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def check_tau2(limit: int = 10) -> dict:
    path = Path("evals/public_suite/scenarios_public_tool_cs.jsonl")
    rows = _load(path)
    sample = rows[:limit]
    errors = []
    for row in sample:
        for key in ("id", "input", "expected_tools_cs", "expected_actions"):
            if not row.get(key):
                errors.append(f"{row.get('id')}: missing {key}")
                break
    splits = {}
    for row in rows:
        split = row.get("split") or "unknown"
        splits[split] = splits.get(split, 0) + 1
    return {
        "suite": "tau2_retail_cs_mapped",
        "path": str(path),
        "status": "pass" if not errors else "fail",
        "total": len(rows),
        "splits": splits,
        "checked": len(sample),
        "adapter": "lossy_tau2_to_cs_tool_selection",
        "native_harness": False,
        "lossy": True,
        "mock_tools": True,
        "errors": errors,
        "notes": [
            "Only tool selection via 4 CS tools; not native tau2 environment/DB.",
            "107/112 tasks expect escalate; public-test 40 is frozen for final.",
        ],
    }


def check_bfcl() -> dict:
    path = Path("public_data/raw/bfcl/gorilla/berkeley-function-call-leaderboard/bfcl_eval/data")
    if not path.exists():
        return {
            "suite": "bfcl",
            "path": str(path),
            "status": "pending",
            "reason": "BFCL raw data not downloaded; adapter schema not validated.",
        }
    files = sorted(path.glob("BFCL_v4_*.json"))
    counts = {}
    errors = []
    sample_checked = 0
    for file in files:
        category = file.stem.replace("BFCL_v4_", "")
        count = 0
        with file.open(encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                count += 1
                if sample_checked < 10 and file.name == "BFCL_v4_simple_python.json":
                    row = json.loads(line)
                    if not all(k in row for k in ("id", "question", "function")):
                        errors.append(f"{category}: missing required field")
                    sample_checked += 1
        counts[category] = count
    return {
        "suite": "bfcl_v4",
        "path": str(path),
        "status": "present_not_adapted" if not errors else "fail",
        "files": len(files),
        "total_tasks": sum(counts.values()),
        "categories": counts,
        "sample_checked": sample_checked,
        "native_harness": False,
        "errors": errors,
        "reason": "raw data present and schema readable; no BFCL native adapter/evaluator wired; do not report model score.",
    }


def main() -> None:
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "not_model_eval": True,
        "results": [check_tau2(), check_bfcl()],
    }
    out = Path("evals/results/public/benchmarks/adapter_smoke.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
