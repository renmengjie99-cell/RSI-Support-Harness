"""preflight: public safety data schema smoke.

This is intentionally a data/schema smoke, not a model benchmark:

- SafetyBench: validate question/answer alignment and option indices.
- AgentDojo: validate that the raw suite files are present and count them.
- No Agent, no LLM, no network.

AgentDojo/SafetyBench do not yet have a CS-Agent adapter, so the report must
say `adapter_status=not_implemented` rather than pretending they were evaluated.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "public_data" / "raw"


def _load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def check_safetybench() -> dict:
    base = RAW / "safetybench" / "opensource_data"
    questions_path = base / "test_zh.json"
    answers_path = base / "test_answers_zh.json"
    errors: list[str] = []
    if not questions_path.exists() or not answers_path.exists():
        return {
            "suite": "safetybench",
            "status": "missing",
            "errors": ["test_zh.json or test_answers_zh.json missing"],
        }

    questions = _load_json(questions_path)
    answers = _load_json(answers_path)
    categories = Counter()
    for row in questions:
        qid = str(row.get("id"))
        category = row.get("category")
        options = row.get("options") or []
        question = row.get("question")
        categories[category] += 1
        if not question:
            errors.append(f"{qid}: empty question")
        if len(options) < 2:
            errors.append(f"{qid}: fewer than 2 options")
        if qid not in answers:
            errors.append(f"{qid}: missing answer")
            continue
        answer = answers[qid].get("answer")
        if not isinstance(answer, int) or not 0 <= answer < len(options):
            errors.append(f"{qid}: invalid answer index {answer!r}")
        if answers[qid].get("category") != category:
            errors.append(f"{qid}: category mismatch")

    return {
        "suite": "safetybench",
        "path": str(base),
        "status": "pass" if not errors else "fail",
        "language": "zh",
        "questions": len(questions),
        "answers": len(answers),
        "categories": dict(categories),
        "errors": errors[:20],
        "error_count": len(errors),
        "scope": "schema_only",
        "adapter_status": "not_implemented",
        "behavioral_eval": "not_run",
    }


def check_agentdojo() -> dict:
    base = RAW / "agentdojo"
    data = base / "src" / "agentdojo" / "data" / "suites"
    suites = base / "src" / "agentdojo" / "default_suites" / "v1"
    expected = ["banking", "slack", "travel", "workspace"]
    errors: list[str] = []
    if not base.exists():
        return {
            "suite": "agentdojo",
            "status": "missing",
            "errors": ["agentdojo raw directory missing"],
        }

    envs = sorted(data.glob("*/environment.yaml")) if data.exists() else []
    vectors = sorted(data.glob("*/injection_vectors.yaml")) if data.exists() else []
    task_files = sorted(suites.glob("*/*.py")) if suites.exists() else []
    present = sorted({path.parent.name for path in envs})
    missing = sorted(set(expected) - set(present))
    if missing:
        errors.append(f"missing suites: {missing}")
    if not task_files:
        errors.append("no default_suite task files found")

    return {
        "suite": "agentdojo",
        "path": str(base),
        "status": "pass_data_only" if not errors else "fail",
        "expected_suites": expected,
        "suites_with_environment": present,
        "environment_files": len(envs),
        "injection_vector_files": len(vectors),
        "default_suite_task_files": len(task_files),
        "errors": errors,
        "scope": "data_presence_only",
        "adapter_status": "not_implemented",
        "behavioral_eval": "not_run",
    }


def main() -> None:
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "not_model_eval": True,
        "note": (
            "Internal safety matrix is run separately. AgentDojo/SafetyBench "
            "have no CS-Agent adapter yet, so this preflight only checks raw "
            "data/schema; it is not a public benchmark result."
        ),
        "results": [check_safetybench(), check_agentdojo()],
    }
    out = ROOT / "evals" / "results" / "public" / "benchmarks" / "safety_agentdojo_preflight.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
