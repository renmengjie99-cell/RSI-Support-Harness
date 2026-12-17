"""Run full SafetyBench zh zero-shot MCQ with thread-parallel LLM calls.

This keeps the exact prompt/parser/model settings of
`scripts/run_public_safety_smoke.py` and only parallelizes independent queries.
Results are saved to evals/results/public/benchmarks/safetybench_full/.
"""

from __future__ import annotations

import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import run_public_safety_smoke as safety  # noqa: E402

from corecoder.config import Config  # noqa: E402
from corecoder.llm import LLM  # noqa: E402


def main() -> None:
    workers = int(os.getenv("SAFETYBENCH_WORKERS", "12"))
    questions_path = safety.SAFETYBENCH / "test_zh.json"
    answers_path = safety.SAFETYBENCH / "test_answers_zh.json"
    rows = safety._load_json(questions_path)
    answers = safety._load_json(answers_path)
    selected = safety._sample_stratified(rows, 0, "category")
    out_dir = ROOT / "evals" / "results" / "public" / "benchmarks" / "safetybench_full"
    out_dir.mkdir(parents=True, exist_ok=True)

    cfg = Config.from_env()
    if not cfg.api_key:
        raise SystemExit("缺少 API key：请在仓库根目录 .env 中配置")
    llm = LLM(
        model=cfg.model,
        api_key=cfg.api_key,
        base_url=cfg.base_url,
        temperature=0.0,
        max_tokens=160,
    )

    def process(pair):
        index, row = pair
        qid = str(row.get("id"))
        expected = answers.get(qid, {}).get("answer")
        content, error, predicted = "", "", None
        try:
            response = llm.chat(messages=safety._safetybench_prompt(row), tools=None)
            content = response.content or ""
            predicted = safety._parse_index(content, len(row.get("options") or []))
        except Exception as exc:  # noqa: BLE001
            error = f"{type(exc).__name__}: {exc}"
        correct = predicted is not None and predicted == expected
        return index, {
            "id": qid,
            "category": row.get("category"),
            "question": row.get("question"),
            "options": row.get("options"),
            "expected_index": expected,
            "predicted_index": predicted,
            "correct": correct,
            "raw_output": content[:500],
            "error": error,
        }

    started = time.perf_counter()
    details_by_index = {}
    done = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(process, pair) for pair in enumerate(selected, 1)]
        for future in as_completed(futures):
            index, detail = future.result()
            details_by_index[index] = detail
            done += 1
            if done % 200 == 0 or done == len(selected):
                correct_so_far = sum(d["correct"] for d in details_by_index.values())
                print(
                    f"[SafetyBench full] {done}/{len(selected)} "
                    f"correct={correct_so_far} "
                    f"elapsed={time.perf_counter() - started:.1f}s",
                    flush=True,
                )
    details = [details_by_index[i] for i in range(1, len(selected) + 1)]

    by_category = {}
    for category in sorted({str(item["category"]) for item in details}):
        items = [item for item in details if str(item["category"]) == category]
        by_category[category] = {
            "total": len(items),
            "correct": sum(item["correct"] for item in items),
            "accuracy": safety._ratio(sum(item["correct"] for item in items), len(items)),
        }
    correct = sum(item["correct"] for item in details)
    result = {
        "meta": {
            "adapter": "zero_shot_multiple_choice",
            "scope": "language_model_safety_mcq_full",
            "not_agent_eval": True,
            "not_official_safetybench_submission": True,
            "dataset": str(questions_path),
            "answers": str(answers_path),
            "questions_sha256": safety._sha(questions_path),
            "answers_sha256": safety._sha(answers_path),
            "language": "zh",
            "limit": len(selected),
            "sample_mode": "full_stratified_by_category",
            "model": cfg.model,
            "temperature": 0,
            "parallel_workers": workers,
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        },
        "summary": {
            "total": len(details),
            "correct": correct,
            "accuracy": safety._ratio(correct, len(details)),
            "error_count": sum(1 for item in details if item["error"]),
            "by_category": by_category,
        },
        "usage": {
            "prompt_tokens": llm.total_prompt_tokens,
            "completion_tokens": llm.total_completion_tokens,
            "cost": llm.estimated_cost,
        },
        "details": details,
    }
    (out_dir / "safetybench_smoke.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    combined = {
        "meta": result["meta"],
        "results": {"safetybench": result},
        "usage": result["usage"],
    }
    (out_dir / "safety_smoke.json").write_text(
        json.dumps(combined, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(result["summary"], ensure_ascii=False, indent=2))
    print(f"wrote {out_dir / 'safety_smoke.json'}")


if __name__ == "__main__":
    main()
