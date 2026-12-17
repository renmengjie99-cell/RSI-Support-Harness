"""Listwise LLM reranker for the DuReader retrieval smoke.

Input is a `dureader_rag.py` result with `top_hits` (e.g., top-20).
The model sees the query plus numbered candidate passages and selects the
passage that best answers the query. This is a reader/reranker smoke, not
DuReader ROUGE evaluation.

Usage:
    python evals/dureader_llm_rerank.py \
      --result evals/results/dureader_smoke100_all_doctop5_top20.json \
      --out evals/results/dureader_smoke100_llm_rerank20.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from corecoder.config import Config  # noqa: E402
from corecoder.llm import LLM  # noqa: E402


def _parse_index(content: str, count: int) -> int | None:
    text = (content or "").strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    try:
        data = json.loads(text)
        value = data.get("index") if isinstance(data, dict) else data
        if isinstance(value, str) and value.strip().isdigit():
            value = int(value.strip())
        if isinstance(value, int) and 1 <= value <= count:
            return value
    except (ValueError, TypeError):
        pass
    match = re.search(r"\b([0-9]{1,2})\b", text)
    if match:
        value = int(match.group(1))
        if 1 <= value <= count:
            return value
    return None


def _prompt(query: str, hits: list[dict]) -> list[dict]:
    lines = []
    for index, hit in enumerate(hits, 1):
        text = (hit.get("title", "") + "\n" + hit.get("text", ""))[:700]
        lines.append(f"[{index}] {text}")
    return [
        {
            "role": "system",
            "content": (
                "You are a retrieval reranker. Given a question and numbered "
                "candidate passages, choose the one passage that best answers "
                "the question. Return JSON only: {\"index\": <1-based number>}."
            ),
        },
        {
            "role": "user",
            "content": f"Question:\n{query}\n\nCandidates:\n" + "\n\n".join(lines),
        },
    ]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    ap.add_argument("--out", default="evals/results/dureader_llm_rerank.json")
    ap.add_argument("--top-n", type=int, default=20)
    args = ap.parse_args()

    payload = json.loads(Path(args.result).read_text(encoding="utf-8"))
    cfg = Config.from_env()
    if not cfg.api_key:
        raise SystemExit("缺少 API key：请在仓库根目录 .env 中配置")
    llm = LLM(
        model=cfg.model,
        api_key=cfg.api_key,
        base_url=cfg.base_url,
        temperature=0.0,
        max_tokens=64,
    )

    details = []
    selected_hits = 0
    fallback = 0
    for index, item in enumerate(payload["details"], 1):
        hits = item.get("top_hits") or []
        hits = hits[: args.top_n]
        selected_index = None
        raw = ""
        error = ""
        if hits:
            try:
                response = llm.chat(messages=_prompt(item["query"], hits), tools=None)
                raw = response.content or ""
                selected_index = _parse_index(raw, len(hits))
            except Exception as exc:  # noqa: BLE001
                error = f"{type(exc).__name__}: {exc}"
        if selected_index is None:
            selected_index = 1
            fallback += 1
        selected = hits[selected_index - 1]
        hit = selected.get("passage_id") == item.get("gold_passage_id")
        selected_hits += int(hit)
        details.append(
            {
                "id": item["id"],
                "query": item["query"],
                "gold_passage_id": item.get("gold_passage_id"),
                "selected_index": selected_index,
                "selected_passage_id": selected.get("passage_id"),
                "selected_title": selected.get("title"),
                "hit": hit,
                "fallback": selected_index == 1 and not raw,
                "raw_output": raw[:200],
                "error": error,
                "top_hits": hits,
            }
        )
        print(
            f"[{index:03d}/{len(payload['details']):03d}] {item['id']} "
            f"{'OK' if hit else 'FAIL'} selected={selected_index}",
            flush=True,
        )

    summary = {
        "total": len(details),
        "selected_hits": selected_hits,
        "selection_accuracy": round(selected_hits / len(details), 4) if details else 0.0,
        "fallback": fallback,
        "top_n": args.top_n,
    }
    result = {
        "meta": {
            "adapter": "listwise_llm_reranker",
            "scope": "rerank_only",
            "not_rouge_eval": True,
            "model": cfg.model,
            "temperature": 0,
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "input": args.result,
            "notes": [
                "Selects one passage from the existing top-N retrieval list.",
                "Not a full DuReader answer/ROUGE evaluation.",
            ],
        },
        "summary": summary,
        "details": details,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"written: {out}")


if __name__ == "__main__":
    main()
