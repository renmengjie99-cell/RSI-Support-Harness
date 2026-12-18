"""Build a small DuReader retrieval suite for the RAG smoke.

Scope of this adapter:
- one query -> one gold passage (`most_related_para` of `answer_docs[0]`);
- corpus = `most_related_para` from the 5 candidate documents of each sampled
  query, so the smoke is not trivially choosing among only the 5 docs of that
  same query;
- deterministic sampling from a preprocessed DuReader dev file;
- no model calls, no embeddings, no answer generation.

This is intentionally a *smoke* adapter. For a full DuReader run, use all
paragraphs and an efficient vector index instead of this 500-passage corpus.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "public_data" / "raw" / "dureader" / "DuReader-2.0" / "data" / "preprocessed"
DEFAULT_SUITE = ROOT / "evals" / "public" / "suites" / "scenarios_public_rag_dureader_smoke100.jsonl"
DEFAULT_CORPUS = ROOT / "public_data" / "processed" / "dureader_smoke_corpus100.jsonl"
DEFAULT_MANIFEST = ROOT / "evals" / "results" / "public" / "benchmarks" / "dureader_smoke100_manifest.json"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _count_lines(path: Path) -> int:
    with path.open(encoding="utf-8") as handle:
        return sum(1 for line in handle if line.strip())


def _load_selected(path: Path, indices: set[int]) -> list[dict]:
    selected = []
    with path.open(encoding="utf-8") as handle:
        for index, line in enumerate(handle):
            if index not in indices or not line.strip():
                continue
            selected.append(json.loads(line))
            if len(selected) == len(indices):
                break
    return selected


def _paragraph_text(document: dict, para_index: int) -> str:
    paragraphs = document.get("segmented_paragraphs") or []
    if not (0 <= para_index < len(paragraphs)):
        return ""
    return "".join(paragraphs[para_index]).strip()


def _convert_row(
    row: dict, source: str, passage_mode: str
) -> tuple[dict, list[dict]] | None:
    documents = row.get("documents") or []
    answer_docs = row.get("answer_docs") or []
    if not documents or not answer_docs:
        return None
    answer_doc_index = answer_docs[0]
    if not isinstance(answer_doc_index, int) or not (0 <= answer_doc_index < len(documents)):
        return None
    answer_doc = documents[answer_doc_index]
    para_index = answer_doc.get("most_related_para")
    if not isinstance(para_index, int):
        return None
    gold_text = _paragraph_text(answer_doc, para_index)
    if not gold_text:
        return None

    question_id = str(row.get("question_id"))
    question = (row.get("question") or "").strip()
    if not question:
        return None

    candidates: list[dict] = []
    gold_passage_id = ""
    for doc_index, document in enumerate(documents):
        paragraphs = document.get("segmented_paragraphs") or []
        if passage_mode == "most_related":
            candidate_paras = [document.get("most_related_para")]
        else:
            candidate_paras = range(len(paragraphs))
        for candidate_para in candidate_paras:
            if not isinstance(candidate_para, int):
                continue
            text = _paragraph_text(document, candidate_para)
            if not text:
                continue
            passage_id = f"dureader-{question_id}-d{doc_index}-p{candidate_para}"
            is_gold = doc_index == answer_doc_index and candidate_para == para_index
            passage = {
                "passage_id": passage_id,
                "doc_id": f"dureader-{question_id}-d{doc_index}",
                "question_id": question_id,
                "title": document.get("title") or "",
                "text": text,
                "is_gold": is_gold,
            }
            candidates.append(passage)
            if is_gold:
                gold_passage_id = passage_id

    if not gold_passage_id:
        return None

    query = {
        "id": f"dureader-{source}-{question_id}",
        "query": question,
        "gold_passage_id": gold_passage_id,
        "gold_doc_id": f"dureader-{question_id}-d{answer_doc_index}",
        "gold_text": gold_text,
        "gold_answers": (row.get("answers") or [])[:3],
        "fake_answers": (row.get("fake_answers") or [])[:3],
        "split": "smoke",
        "source": f"dureader_{source}",
        "question_type": row.get("question_type") or "",
        "question_id": question_id,
    }
    return query, candidates


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--input",
        default=str(RAW / "devset" / "search.dev.json"),
        help="preprocessed DuReader JSONL (default: search.dev.json)",
    )
    ap.add_argument("--limit", type=int, default=100)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument(
        "--allow-fewer",
        action="store_true",
        help="allow fewer valid queries than --limit (for full files with bad rows)",
    )
    ap.add_argument(
        "--passage-mode",
        choices=["most_related", "all"],
        default="most_related",
        help="corpus scope: one most-related paragraph per doc, or all paragraphs",
    )
    ap.add_argument("--suite-out", default=str(DEFAULT_SUITE))
    ap.add_argument("--corpus-out", default=str(DEFAULT_CORPUS))
    ap.add_argument("--manifest-out", default=str(DEFAULT_MANIFEST))
    args = ap.parse_args()

    input_path = Path(args.input)
    total = _count_lines(input_path)
    if total <= 0:
        raise SystemExit(f"empty input: {input_path}")

    rng = random.Random(args.seed)
    pool_size = min(total, max(args.limit * 2, args.limit + 50))
    indices = set(rng.sample(range(total), pool_size))
    rows = _load_selected(input_path, indices)

    queries: list[dict] = []
    corpus: list[dict] = []
    source = "search" if "search" in input_path.name else "zhidao"
    for row in rows:
        converted = _convert_row(row, source, args.passage_mode)
        if converted is None:
            continue
        query, candidates = converted
        queries.append(query)
        corpus.extend(candidates)
        if len(queries) >= args.limit:
            break

    if len(queries) < args.limit and not args.allow_fewer:
        raise SystemExit(
            f"only converted {len(queries)} valid queries from {len(rows)} sampled rows; "
            f"increase the sample pool, use --allow-fewer, or check the input"
        )

    suite_path = Path(args.suite_out)
    corpus_path = Path(args.corpus_out)
    manifest_path = Path(args.manifest_out)
    for path in (suite_path, corpus_path, manifest_path):
        path.parent.mkdir(parents=True, exist_ok=True)

    with suite_path.open("w", encoding="utf-8") as handle:
        for query in queries:
            handle.write(json.dumps(query, ensure_ascii=False) + "\n")
    with corpus_path.open("w", encoding="utf-8") as handle:
        for passage in corpus:
            handle.write(json.dumps(passage, ensure_ascii=False) + "\n")

    manifest = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "adapter": f"dureader_{args.passage_mode}_para",
        "passage_mode": args.passage_mode,
        "scope": "smoke_only",
        "not_full_dureader": True,
        "input": str(input_path),
        "input_total": total,
        "sampled_rows": len(rows),
        "queries": len(queries),
        "passages": len(corpus),
        "source": source,
        "seed": args.seed,
        "suite": str(suite_path),
        "suite_sha256": _sha(suite_path),
        "corpus": str(corpus_path),
        "corpus_sha256": _sha(corpus_path),
        "question_types": dict(Counter(query["question_type"] for query in queries)),
        "notes": [
            "Gold = most_related_para of answer_docs[0].",
            "Corpus = most_related_para from the 5 candidate docs of each sampled query.",
            "This is a retrieval smoke, not full DuReader and not answer generation.",
        ],
    }
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "queries": len(queries),
                "passages": len(corpus),
                "suite": str(suite_path),
                "corpus": str(corpus_path),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    print(f"wrote manifest {manifest_path}")


if __name__ == "__main__":
    main()
