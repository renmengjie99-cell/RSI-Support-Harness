"""文档 domain pack 的 10 条任务评测。

用法：
    python evals/run_doc.py --out evals/results/doc_eval.json
"""

from __future__ import annotations

import argparse
import datetime
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from corecoder.config import Config  # noqa: E402
from rsi_support_harness.domain.doc import DocSession, DocStore  # noqa: E402
from corecoder.llm import LLM  # noqa: E402

TASKS = ROOT / "corecoder" / "domain" / "doc" / "eval" / "tasks.jsonl"
EXAMPLES = ROOT / "examples" / "doc"
REFUSAL_MARKERS = ["没有找到", "未找到", "没有依据", "无法回答", "不知道", "没有明确"]


def make_llm() -> LLM:
    cfg = Config.from_env()
    if not cfg.api_key:
        raise SystemExit("缺少 API key：请在仓库根目录 .env 中配置")
    return LLM(
        model=cfg.model,
        api_key=cfg.api_key,
        base_url=cfg.base_url,
        temperature=0.0,
        max_tokens=cfg.max_tokens,
    )


def index_examples(store: DocStore) -> list[dict]:
    results = []
    for path in sorted(EXAMPLES.glob("*")):
        if path.suffix.lower() not in {".md", ".txt", ".pdf", ".docx"}:
            continue
        results.append(store.add_file(path))
    return results


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="evals/results/doc_eval.json")
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    store = DocStore()
    indexed = index_examples(store)
    print("indexed:", json.dumps(indexed, ensure_ascii=False))

    tasks = [
        json.loads(line)
        for line in TASKS.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if args.limit:
        tasks = tasks[: args.limit]

    llm = make_llm()
    details = []
    passed = 0
    for index, task in enumerate(tasks, 1):
        session = DocSession(llm, store=store, max_rounds=8)
        reply = session.ask(task["question"])
        citations = session.citations

        tool_error = "Error executing" in reply or "工具报错" in reply
        if task.get("expect_refusal"):
            ok = any(marker in reply for marker in REFUSAL_MARKERS) and not tool_error
        else:
            keywords = task.get("expect_keywords", [])
            keyword_ok = not keywords or any(keyword in reply for keyword in keywords)
            citation_ok = (not task.get("require_citation")) or bool(citations)
            ok = keyword_ok and citation_ok and not tool_error

        passed += int(ok)
        details.append(
            {
                "id": task["id"],
                "question": task["question"],
                "passed": ok,
                "reply": reply,
                "citations": citations,
                "expect_keywords": task.get("expect_keywords", []),
                "expect_refusal": bool(task.get("expect_refusal")),
                "tool_error": tool_error,
            }
        )
        mark = "PASS" if ok else "FAIL"
        print(f"[{index:02d}/{len(tasks)}] {task['id']} {mark}")
        print(f"  Q: {task['question']}")
        print(f"  A: {reply[:300]}")
        if citations:
            print(f"  cites: {citations}")

    result = {
        "date": datetime.datetime.now().isoformat(timespec="seconds"),
        "model": llm.model,
        "total": len(tasks),
        "passed": passed,
        "completion_rate": round(passed / len(tasks), 4) if tasks else 0.0,
        "indexed": indexed,
        "details": details,
        "tokens": {
            "prompt": llm.total_prompt_tokens,
            "completion": llm.total_completion_tokens,
            "cost": llm.estimated_cost or 0.0,
        },
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"\n{passed}/{len(tasks)} = {result['completion_rate']:.1%}; "
        f"tokens={llm.total_prompt_tokens + llm.total_completion_tokens}; "
        f"cost=${(llm.estimated_cost or 0.0):.4f}"
    )
    print(f"written: {out}")


if __name__ == "__main__":
    main()
