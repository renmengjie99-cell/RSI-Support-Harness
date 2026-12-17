"""Reader layer for the DuReader smoke.

The retrieval result supplies top-N candidate passages. The reader sees the
question and those passages, answers from them, and cites passage numbers.
Evaluation uses token F1/EM against the DuReader reference answers and checks
whether cited passages actually cover the reference answer.

This is a smoke reader, not a full DuReader ROUGE/BLEU submission.

Usage:
    python evals/dureader_reader.py \
      --result evals/results/dureader_smoke100_all_doctop5_top10.json \
      --suite evals/public_suite/scenarios_public_rag_dureader_smoke100_all.jsonl \
      --out evals/results/dureader_smoke100_reader_top10.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from corecoder.config import Config  # noqa: E402
from corecoder.llm import LLM  # noqa: E402
from evals.dureader_metrics import (  # noqa: E402
    answer_coverage,
    exact_match,
    token_f1,
    tokens,
)


def _load_jsonl(path: Path) -> list[dict]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _parse_output(content: str, count: int) -> tuple[str, list[int], str]:
    text = (content or "").strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    try:
        data = json.loads(text)
        answer = str(data.get("answer", "")).strip()
        evidence = str(data.get("evidence", "")).strip()
        citations = []
        for item in data.get("citations", []) or []:
            if isinstance(item, str) and item.strip().isdigit():
                item = int(item.strip())
            if isinstance(item, int) and 1 <= item <= count:
                citations.append(item)
        return answer, sorted(set(citations)), evidence
    except (ValueError, TypeError):
        return text, [], ""


def _prompt(query: str, hits: list[dict], style: str = "medium") -> list[dict]:
    lines = []
    for index, hit in enumerate(hits, 1):
        text = (hit.get("title", "") + "\n" + hit.get("text", ""))[:700]
        lines.append(f"[{index}] {text}")
    if style == "extractive":
        instruction = (
            "你是中文问答阅读器。先从候选段落中摘出能支持答案的原文 evidence，"
            "再基于 evidence 给出不超过 120 个汉字的短答案。"
            "不要使用候选之外的知识，不要编造。"
            "如果候选不足以回答，answer 写“无法确认”，evidence 和 citations 为空。"
            '只输出 JSON：{"evidence":"原文片段","answer":"...","citations":[1,2]}。'
            "citations 是最多 2 个直接支持答案的候选编号。"
        )
    elif style == "long":
        instruction = (
            "你是中文问答阅读器。只根据给定的候选段落回答，不要使用外部知识。"
            "给出最终结论和必要的关键事实，不要编造。"
            "如果候选段落不足以回答，answer 写“无法确认”，citations 为空。"
            '只输出 JSON：{"answer":"...","citations":[1,2]}。'
            "citations 是直接支持答案的候选编号，最多 2 个。"
        )
    else:
        instruction = (
            "你是中文问答阅读器。只根据给定的候选段落回答，不要使用外部知识。"
            "答案要直接：给最终结论和关键事实，不超过 120 个汉字，"
            "不要复述问题，不要写“根据候选段落”之类的解释。"
            "如果候选段落不足以回答，answer 写“无法确认”，citations 为空。"
            '只输出 JSON：{"answer":"...","citations":[1,2]}。'
            "citations 是直接支持答案的候选编号，最多 2 个。"
        )
    return [
        {
            "role": "system",
            "content": instruction,
        },
        {
            "role": "user",
            "content": f"问题：\n{query}\n\n候选段落：\n" + "\n\n".join(lines),
        },
    ]


def _split_sentences(text: str) -> list[str]:
    pieces = re.split(r"(?<=[。！？!?；;])\s*", text or "")
    return [piece.strip() for piece in pieces if piece.strip()]


def _compress_hits(
    query: str,
    hits: list[dict],
    max_hits: int = 8,
    max_sentences: int = 2,
) -> list[dict]:
    """Keep the query-relevant sentence(s) from each candidate.

    This is a lightweight compressor, not a learned reranker. It keeps the
    original citation indices (1-based order after selection) stable for the
    reader and avoids feeding 50 long passages into the prompt.
    """
    query_terms = set(tokens(query))
    candidates = []
    for hit in hits:
        sentences = _split_sentences(hit.get("text", ""))
        if not sentences:
            sentences = [hit.get("text", "")]
        scored = []
        for sentence in sentences:
            sentence_terms = set(tokens(sentence))
            overlap = (
                len(query_terms & sentence_terms) / max(len(query_terms), 1)
                if query_terms
                else 0.0
            )
            scored.append((overlap, sentence))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        chosen = [sentence for _, sentence in scored[:max_sentences]]
        compressed = "".join(chosen)[:1200]
        candidates.append(
            {
                **hit,
                "text": compressed,
                "_sentence_overlap": scored[0][0] if scored else 0.0,
                "_rank_score": float(hit.get("score", 0.0)),
            }
        )
    candidates.sort(
        key=lambda hit: (hit["_rank_score"], hit["_sentence_overlap"]),
        reverse=True,
    )
    selected = []
    per_doc: dict[str, int] = {}
    for hit in candidates:
        doc_id = hit.get("doc_id", "")
        if per_doc.get(doc_id, 0) >= 2:
            continue
        selected.append(hit)
        per_doc[doc_id] = per_doc.get(doc_id, 0) + 1
        if len(selected) >= max_hits:
            break
    return selected


def _process_item(index: int, total: int, item: dict, suite: dict, llm, args) -> dict:
    query = suite.get(item["id"], {})
    references = query.get("gold_answers") or item.get("gold_answers") or [item.get("gold_text", "")]
    raw_hits = (item.get("top_hits") or [])[: args.top_n]
    if args.compress_top_n > 0:
        hits = _compress_hits(
            item["query"],
            raw_hits[: args.compress_top_n],
            max_hits=args.compress_hits,
            max_sentences=args.compress_sentences,
        )
    else:
        hits = raw_hits
    answer, citations, evidence, raw, error = "", [], "", "", ""
    if hits:
        try:
            response = llm.chat(
                messages=_prompt(item["query"], hits, args.answer_style),
                tools=None,
            )
            raw = response.content or ""
            answer, citations, evidence = _parse_output(raw, len(hits))
        except Exception as exc:  # noqa: BLE001
            error = f"{type(exc).__name__}: {exc}"
    answer_recall = answer_coverage(answer, references)
    f1 = token_f1(answer, references)
    em = exact_match(answer, references)
    cited_coverages = [
        answer_coverage(hits[i - 1]["text"], references)
        for i in citations
        if 0 < i <= len(hits)
    ]
    citation_ok = bool(cited_coverages) and max(cited_coverages) >= args.citation_coverage
    detail = {
        "id": item["id"],
        "query": item["query"],
        "gold_answers": references,
        "answer": answer,
        "evidence": evidence,
        "citations": citations,
        "f1": f1,
        "answer_recall": answer_recall,
        "exact_match": em,
        "citation_supported": citation_ok,
        "citation_coverages": cited_coverages,
        "abstained": (not answer) or answer in {"无法确认", "无法回答"},
        "raw_output": raw[:800],
        "error": error,
        "top_hits": hits,
    }
    print(
        f"[{index:03d}/{total:03d}] {item['id']} "
        f"F1={f1:.3f} EM={int(em)} citations={citations}",
        flush=True,
    )
    return detail


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    ap.add_argument("--suite", default="evals/public_suite/scenarios_public_rag_dureader_smoke100_all.jsonl")
    ap.add_argument("--out", default="evals/results/dureader_reader.json")
    ap.add_argument("--top-n", type=int, default=10)
    ap.add_argument(
        "--answer-style",
        choices=["medium", "long", "extractive"],
        default="medium",
    )
    ap.add_argument("--citation-coverage", type=float, default=0.5)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument(
        "--compress-top-n",
        type=int,
        default=0,
        help="if >0, first select this many hits by sentence overlap before prompting",
    )
    ap.add_argument("--compress-hits", type=int, default=8)
    ap.add_argument("--compress-sentences", type=int, default=2)
    args = ap.parse_args()

    payload = json.loads(Path(args.result).read_text(encoding="utf-8"))
    suite = {row["id"]: row for row in _load_jsonl(Path(args.suite))}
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

    total_items = len(payload["details"])
    indexed_items = list(enumerate(payload["details"], 1))
    if args.workers <= 1:
        details = [
            _process_item(index, total_items, item, suite, llm, args)
            for index, item in indexed_items
        ]
    else:
        with ThreadPoolExecutor(max_workers=args.workers) as executor:
            details = list(
                executor.map(
                    lambda pair: _process_item(
                        pair[0], total_items, pair[1], suite, llm, args
                    ),
                    indexed_items,
                )
            )

    f1_total = sum(item["f1"] for item in details)
    coverage_total = sum(item["answer_recall"] for item in details)
    em_count = sum(int(item["exact_match"]) for item in details)
    citation_supported = sum(int(item["citation_supported"]) for item in details)
    citation_precision_values = [
        sum(c >= args.citation_coverage for c in item["citation_coverages"])
        / len(item["citation_coverages"])
        for item in details
        if item["citation_coverages"]
    ]
    abstained = sum(int(item["abstained"]) for item in details)

    total = len(details)
    summary = {
        "total": total,
        "reader_f1": round(f1_total / total, 4) if total else 0.0,
        "reader_recall": round(coverage_total / total, 4) if total else 0.0,
        "reader_em": round(em_count / total, 4) if total else 0.0,
        "citation_support": round(citation_supported / total, 4) if total else 0.0,
        "citation_precision": round(
            sum(citation_precision_values) / len(citation_precision_values), 4
        )
        if citation_precision_values
        else 0.0,
        "abstained": abstained,
        "citation_coverage_threshold": args.citation_coverage,
        "top_n": args.top_n,
    }
    result = {
        "meta": {
            "adapter": "extractive_llm_reader",
            "scope": "reader_smoke",
            "not_rouge_eval": True,
            "model": cfg.model,
            "temperature": 0,
            "answer_style": args.answer_style,
            "workers": args.workers,
            "compress_top_n": args.compress_top_n,
            "compress_hits": args.compress_hits if args.compress_top_n else 0,
            "compress_sentences": args.compress_sentences if args.compress_top_n else 0,
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "input": args.result,
            "suite": args.suite,
            "notes": [
                "Answers only from retrieved candidates.",
                "F1/EM use DuReader reference answers, not ROUGE.",
                "Citation support is checked with answer-token coverage.",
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
