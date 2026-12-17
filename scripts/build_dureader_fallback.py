"""Build a small fallback suite for DuReader rows without answer_docs.

Official `dureader_eval.py` excludes reference rows with empty `answers`, but
some rows still have non-empty answers while `answer_docs` is missing
(40 search + 30 zhidao in dev). This script recovers those rows by choosing
the paragraph with maximum answer-token coverage as the gold paragraph.

Usage:
  python scripts/build_dureader_fallback.py \
    --input .../preprocessed/devset/search.dev.json \
    --suite-out evals/public_suite/scenarios_public_rag_dureader_search_fallback.jsonl \
    --corpus-out public_data/processed/dureader_search_fallback_corpus.jsonl
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evals.dureader_metrics import answer_coverage  # noqa: E402


def _paragraph_text(document: dict, para_index: int) -> str:
    paragraphs = document.get("segmented_paragraphs") or []
    if not (0 <= para_index < len(paragraphs)):
        return ""
    return "".join(paragraphs[para_index]).strip()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--suite-out", required=True)
    ap.add_argument("--corpus-out", required=True)
    ap.add_argument("--manifest-out", default="")
    args = ap.parse_args()

    input_path = Path(args.input)
    source = "search" if "search" in input_path.name else "zhidao"
    queries = []
    corpus = []
    skipped = 0
    with input_path.open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            answers = [str(item) for item in (row.get("answers") or []) if str(item).strip()]
            if (row.get("answer_docs") or []) or not answers:
                continue
            documents = row.get("documents") or []
            best = None
            best_any = None
            candidates = []
            question = (row.get("question") or "").strip()
            for doc_index, document in enumerate(documents):
                paragraphs = document.get("segmented_paragraphs") or []
                for para_index in range(len(paragraphs)):
                    text = _paragraph_text(document, para_index)
                    if not text:
                        continue
                    coverage = answer_coverage(text, answers)
                    question_coverage = answer_coverage(text, [question]) if question else 0.0
                    passage_id = f"dureader-{row.get('question_id')}-d{doc_index}-p{para_index}"
                    candidate = {
                        "passage_id": passage_id,
                        "doc_id": f"dureader-{row.get('question_id')}-d{doc_index}",
                        "question_id": str(row.get("question_id")),
                        "title": document.get("title") or "",
                        "text": text,
                        "is_gold": False,
                    }
                    candidates.append(candidate)
                    if best_any is None:
                        best_any = (0.0, candidate)
                    key = (coverage, question_coverage)
                    if best is None or key > best[0]:
                        best = (key, candidate)
            if best is None:
                skipped += 1
                continue
            score, gold = best
            if score[0] <= 0 and score[1] <= 0:
                coverage = 0.0
                gold = best_any[1]
            else:
                coverage = score[0]
            gold = dict(gold)
            gold["is_gold"] = True
            gold["answer_coverage"] = coverage
            corpus.extend(candidates)
            queries.append(
                {
                    "id": f"dureader-{source}-{row.get('question_id')}",
                    "query": (row.get("question") or "").strip(),
                    "gold_passage_id": gold["passage_id"],
                    "gold_doc_id": gold["doc_id"],
                    "gold_text": gold["text"],
                    "gold_answers": answers[:3],
                    "fake_answers": (row.get("fake_answers") or [])[:3],
                    "split": "smoke",
                    "source": f"dureader_{source}",
                    "question_type": row.get("question_type") or "",
                    "question_id": str(row.get("question_id")),
                    "fallback_gold": "answer_overlap",
                }
            )

    suite_path = Path(args.suite_out)
    corpus_path = Path(args.corpus_out)
    for path in (suite_path, corpus_path):
        path.parent.mkdir(parents=True, exist_ok=True)
    with suite_path.open("w", encoding="utf-8") as handle:
        for query in queries:
            handle.write(json.dumps(query, ensure_ascii=False) + "\n")
    with corpus_path.open("w", encoding="utf-8") as handle:
        for passage in corpus:
            handle.write(json.dumps(passage, ensure_ascii=False) + "\n")

    manifest = {
        "input": str(input_path),
        "source": source,
        "queries": len(queries),
        "passages": len(corpus),
        "skipped": skipped,
        "suite": str(suite_path),
        "corpus": str(corpus_path),
        "suite_sha256": hashlib.sha256(suite_path.read_bytes()).hexdigest(),
        "corpus_sha256": hashlib.sha256(corpus_path.read_bytes()).hexdigest(),
        "gold_fallback": "paragraph with maximum answer token coverage",
    }
    if args.manifest_out:
        path = Path(args.manifest_out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
