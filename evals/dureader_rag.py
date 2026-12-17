"""Minimal DuReader retrieval smoke.

Input is the suite/corpus built by `scripts/build_dureader_suite.py`:
- query: DuReader question + gold passage id;
- corpus: `most_related_para` from the candidate documents.

This measures retrieval only. It does not generate answers and does not
compute DuReader ROUGE/BLEU.

Usage:
    python evals/dureader_rag.py --dry-run
    python evals/dureader_rag.py --backend dashscope \
      --out evals/results/dureader_smoke100.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import jieba

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from supportloop.rag.embed import HashEmbedder, OpenAICompatEmbedder  # noqa: E402
from evals.dureader_metrics import answer_coverage  # noqa: E402
from evals.regulations_smoke import DashScopeReranker  # noqa: E402

DEFAULT_SUITE = ROOT / "evals" / "public_suite" / "scenarios_public_rag_dureader_smoke100.jsonl"
DEFAULT_CORPUS = ROOT / "public_data" / "processed" / "dureader_smoke_corpus100.jsonl"
DEFAULT_CACHE = ROOT / "data" / "dureader" / "smoke100_embeddings_dashscope_v4.npz"
DEFAULT_OUT = ROOT / "evals" / "results" / "dureader_smoke100.json"


def _load_jsonl(path: Path) -> list[dict]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _texts_sha(texts: list[str]) -> str:
    return hashlib.sha256("\n".join(texts).encode("utf-8")).hexdigest()


def _embed_many(
    embedder, texts: list[str], batch_size: int = 10, workers: int = 1
) -> np.ndarray:
    batches = [texts[start : start + batch_size] for start in range(0, len(texts), batch_size)]
    if workers <= 1:
        vectors = []
        for index, batch in enumerate(batches, 1):
            vectors.extend(embedder.embed(batch))
            if index % 50 == 0 or index == len(batches):
                print(f"[embed] {min(index * batch_size, len(texts))}/{len(texts)}", flush=True)
    else:
        print(
            f"[embed] {len(texts)} texts, batch={batch_size}, workers={workers}",
            flush=True,
        )
        with ThreadPoolExecutor(max_workers=workers) as executor:
            batch_vectors = list(executor.map(embedder.embed, batches))
        vectors = [vector for batch in batch_vectors for vector in batch]
        print(f"[embed] done {len(texts)}/{len(texts)}", flush=True)
    return np.asarray(vectors, dtype=np.float32)


def _load_or_embed(
    embedder,
    texts: list[str],
    cache_path: Path,
    label: str,
    batch_size: int = 10,
    workers: int = 1,
) -> np.ndarray:
    digest = _texts_sha(texts)
    if cache_path.exists():
        try:
            cached = np.load(cache_path, allow_pickle=True)
            if str(cached["sha"]) == digest:
                print(f"[cache] {label} embeddings", flush=True)
                return cached["vectors"]
        except Exception:
            pass
    vectors = _embed_many(embedder, texts, batch_size=batch_size, workers=workers)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    np.savez(cache_path, vectors=vectors, sha=digest)
    return vectors


def _ratio(num: int, den: int) -> float:
    return round(num / den, 4) if den else 0.0


def _normalize(matrix: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return matrix / norms


class LocalBGEEmbedder:
    """Small local BGE encoder, used when the DashScope account/network is unavailable."""

    def __init__(self, model_path: str, max_length: int = 256, threads: int = 32):
        import torch
        from transformers import AutoModel, AutoTokenizer

        torch.set_num_threads(max(1, threads))
        self.torch = torch
        self.tokenizer = AutoTokenizer.from_pretrained(model_path)
        self.model = AutoModel.from_pretrained(model_path).eval()
        self.max_length = max_length

    def embed(self, texts: list[str]) -> list[list[float]]:
        batch = self.tokenizer(
            texts,
            padding=True,
            truncation=True,
            max_length=self.max_length,
            return_tensors="pt",
        )
        with self.torch.inference_mode():
            hidden = self.model(**batch).last_hidden_state[:, 0]
            vectors = self.torch.nn.functional.normalize(hidden, dim=1)
        return vectors.cpu().numpy().astype("float32").tolist()


def _tokenize(text: str) -> list[str]:
    return [
        token.strip()
        for token in jieba.lcut(text)
        if len(token.strip()) >= 2 and not token.strip().isdigit()
    ]


class BM25Index:
    """Small in-memory BM25 index for the smoke corpus."""

    def __init__(self, texts: list[str], k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self.doc_tokens = [_tokenize(text) for text in texts]
        self.doc_len = np.asarray([len(tokens) for tokens in self.doc_tokens], dtype=np.float32)
        self.avgdl = float(self.doc_len.mean()) if len(texts) else 0.0
        self.postings: dict[str, list[tuple[int, int]]] = {}
        for doc_index, tokens in enumerate(self.doc_tokens):
            counts: dict[str, int] = {}
            for token in tokens:
                counts[token] = counts.get(token, 0) + 1
            for token, count in counts.items():
                self.postings.setdefault(token, []).append((doc_index, count))
        self.n_docs = len(texts)

    def scores(self, query: str) -> np.ndarray:
        scores = np.zeros(self.n_docs, dtype=np.float32)
        for token in set(_tokenize(query)):
            postings = self.postings.get(token)
            if not postings:
                continue
            df = len(postings)
            idf = float(np.log(1.0 + (self.n_docs - df + 0.5) / (df + 0.5)))
            for doc_index, tf in postings:
                denom = tf + self.k1 * (
                    1.0 - self.b + self.b * self.doc_len[doc_index] / max(self.avgdl, 1e-9)
                )
                scores[doc_index] += idf * (tf * (self.k1 + 1.0)) / denom
        return scores


def _minmax(scores: np.ndarray) -> np.ndarray:
    low = float(scores.min())
    high = float(scores.max())
    if high - low < 1e-9:
        return np.zeros_like(scores)
    return (scores - low) / (high - low)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--suite", default=str(DEFAULT_SUITE))
    ap.add_argument("--corpus", default=str(DEFAULT_CORPUS))
    ap.add_argument("--backend", choices=["dashscope", "hash", "local"], default="dashscope")
    ap.add_argument(
        "--local-model",
        default="/home/renmengjie/models/bge-small-zh-v1.5",
    )
    ap.add_argument("--local-max-length", type=int, default=256)
    ap.add_argument("--local-threads", type=int, default=32)
    ap.add_argument("--retrieval", choices=["dense", "hybrid", "lexical", "two_view"], default="hybrid")
    ap.add_argument("--fusion", choices=["score", "rrf"], default="score")
    ap.add_argument("--alpha", type=float, default=0.7, help="dense weight in hybrid")
    ap.add_argument(
        "--title-fusion",
        action="store_true",
        help="prepend the document title to passage embedding text",
    )
    ap.add_argument("--top-k", type=int, default=3)
    ap.add_argument("--answer-coverage-threshold", type=float, default=0.5)
    ap.add_argument(
        "--doc-topk",
        type=int,
        default=0,
        help="if >0, first keep top-N docs by max passage score, then rank passages",
    )
    ap.add_argument(
        "--per-doc-cap",
        type=int,
        default=0,
        help="if >0, keep at most N passages per document in the final top-k",
    )
    ap.add_argument("--batch-size", type=int, default=256)
    ap.add_argument("--embed-batch-size", type=int, default=10)
    ap.add_argument("--embed-workers", type=int, default=8)
    ap.add_argument(
        "--rerank-backend",
        choices=["none", "dashscope"],
        default="none",
    )
    ap.add_argument("--rerank-topk", type=int, default=20)
    ap.add_argument(
        "--rerank-cache",
        default=str(ROOT / "data" / "dureader" / "rerank_gte_v2.json"),
    )
    ap.add_argument("--cache", default=str(DEFAULT_CACHE))
    ap.add_argument(
        "--raw-cache",
        default=str(ROOT / "data" / "dureader" / "smoke100_all_embeddings_dashscope_v4.npz"),
        help="passage-only vector cache used by two_view",
    )
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    suite_path = Path(args.suite)
    corpus_path = Path(args.corpus)
    queries = _load_jsonl(suite_path)
    corpus = _load_jsonl(corpus_path)
    if not queries or not corpus:
        raise SystemExit("empty suite or corpus")

    passage_by_id = {item["passage_id"]: item for item in corpus}
    missing = [q["gold_passage_id"] for q in queries if q["gold_passage_id"] not in passage_by_id]
    if missing:
        raise SystemExit(f"gold passage missing from corpus: {missing[:5]}")

    if args.dry_run:
        print(
            json.dumps(
                {
                    "queries": len(queries),
                    "passages": len(corpus),
                    "suite": str(suite_path),
                    "corpus": str(corpus_path),
                    "sample_query": queries[0],
                    "sample_passage": corpus[0],
                },
                ensure_ascii=False,
                indent=2,
            )[:4000]
        )
        return

    cache_path = Path(args.cache)
    passage_texts = [item["text"] for item in corpus]
    passage_embed_texts = [
        f"{item.get('title', '')}\n{item['text']}" if args.title_fusion else item["text"]
        for item in corpus
    ]
    query_texts = [item["query"] for item in queries]
    bm25 = BM25Index(passage_texts) if args.retrieval in ("hybrid", "lexical") else None
    doc_vectors = None
    if args.retrieval == "lexical":
        passage_vectors = None
        query_vectors = None
    else:
        if args.backend == "dashscope":
            embedder = OpenAICompatEmbedder()
        elif args.backend == "local":
            embedder = LocalBGEEmbedder(
                args.local_model,
                max_length=args.local_max_length,
                threads=args.local_threads,
            )
        else:
            embedder = HashEmbedder()
        if args.retrieval == "two_view":
            # Title+passage view ranks documents; passage-only view ranks
            # paragraphs inside the selected documents.
            doc_vectors = _load_or_embed(
                embedder,
                passage_embed_texts,
                cache_path,
                "doc_view",
                batch_size=args.embed_batch_size,
                workers=args.embed_workers,
            )
            passage_vectors = _load_or_embed(
                embedder,
                passage_texts,
                Path(args.raw_cache),
                "passage_view",
                batch_size=args.embed_batch_size,
                workers=args.embed_workers,
            )
        else:
            passage_vectors = _load_or_embed(
                embedder,
                passage_embed_texts,
                cache_path,
                "passage",
                batch_size=args.embed_batch_size,
                workers=args.embed_workers,
            )
        query_vectors = _load_or_embed(
            embedder,
            query_texts,
            cache_path.with_name(cache_path.stem + "_queries" + cache_path.suffix),
            "query",
            batch_size=args.embed_batch_size,
            workers=args.embed_workers,
        )
        # Batch matrix retrieval: normalize once, then score a query batch
        # against the passage matrix.
        passage_vectors = _normalize(passage_vectors)
        query_vectors = _normalize(query_vectors)
        if doc_vectors is not None:
            doc_vectors = _normalize(doc_vectors)

    reranker = (
        DashScopeReranker(cache_path=Path(args.rerank_cache))
        if args.rerank_backend == "dashscope"
        else None
    )
    doc_to_indices: dict[str, list[int]] = {}
    for passage_index, passage in enumerate(corpus):
        doc_to_indices.setdefault(passage["doc_id"], []).append(passage_index)
    details = []
    hits_at_k = 0
    hits_at_1 = 0
    doc_hits_at_k = 0
    answer_hits_at_k = 0
    answer_hits_at_1 = 0
    answer_coverage_total = 0.0
    mrr = 0.0
    pool_size = max(
        args.top_k,
        args.rerank_topk if reranker is not None else args.top_k,
        args.top_k * max(args.per_doc_cap, 1) * 3,
    )
    candidate_count = min(pool_size, len(corpus))
    for batch_start in range(0, len(queries), args.batch_size):
        batch_queries = queries[batch_start : batch_start + args.batch_size]
        batch_scores = (
            query_vectors[batch_start : batch_start + len(batch_queries)]
            @ passage_vectors.T
            if query_vectors is not None
            else None
        )
        batch_doc_scores = (
            query_vectors[batch_start : batch_start + len(batch_queries)]
            @ doc_vectors.T
            if query_vectors is not None and doc_vectors is not None
            else None
        )
        for offset, query in enumerate(batch_queries):
            index = batch_start + offset + 1
            doc_scores_vec = (
                batch_doc_scores[offset] if batch_doc_scores is not None else None
            )
            if args.retrieval == "lexical":
                scores = bm25.scores(query["query"])
            elif bm25 is None:
                scores = batch_scores[offset]
            else:
                dense_scores = batch_scores[offset]
                lexical_scores = bm25.scores(query["query"])
                if args.fusion == "rrf":
                    dense_order = np.argsort(-dense_scores)
                    lexical_order = np.argsort(-lexical_scores)
                    dense_rank = np.empty(len(corpus), dtype=np.float32)
                    lexical_rank = np.empty(len(corpus), dtype=np.float32)
                    dense_rank[dense_order] = np.arange(1, len(corpus) + 1)
                    lexical_rank[lexical_order] = np.arange(1, len(corpus) + 1)
                    scores = 1.0 / (60.0 + dense_rank) + 1.0 / (60.0 + lexical_rank)
                else:
                    scores = (
                        args.alpha * _minmax(dense_scores)
                        + (1.0 - args.alpha) * _minmax(lexical_scores)
                    )
            gold_id = query["gold_passage_id"]
            gold_doc_id = query["gold_doc_id"]
            if args.doc_topk > 0:
                ranking_scores = scores if doc_scores_vec is None else doc_scores_vec
                doc_scores = {
                    doc_id: float(ranking_scores[indices].max())
                    for doc_id, indices in doc_to_indices.items()
                }
                doc_order = sorted(doc_scores, key=lambda doc_id: doc_scores[doc_id], reverse=True)
                doc_rank = (
                    doc_order.index(gold_doc_id) + 1
                    if gold_doc_id in doc_order
                    else None
                )
                candidate_indices = np.asarray(
                    [
                        passage_index
                        for doc_id in doc_order[: args.doc_topk]
                        for passage_index in doc_to_indices[doc_id]
                    ],
                    dtype=np.int64,
                )
                candidate_scores = scores[candidate_indices]
                local_count = min(pool_size, len(candidate_indices))
                local_top = np.argpartition(-candidate_scores, local_count - 1)[:local_count]
                ranked_indices = [
                    int(candidate_indices[i])
                    for i in local_top[np.argsort(-candidate_scores[local_top])]
                ]
            else:
                if candidate_count < len(corpus):
                    top_indices = np.argpartition(-scores, candidate_count - 1)[:candidate_count]
                else:
                    top_indices = np.arange(len(corpus))
                ranked_indices = [
                    int(i) for i in top_indices[np.argsort(-scores[top_indices])]
                ]
                doc_rank = None
            if reranker is not None and ranked_indices:
                rerank_indices = ranked_indices[: args.rerank_topk]
                rerank_docs = [
                    f"{corpus[i].get('title', '')}\n{corpus[i]['text']}"
                    for i in rerank_indices
                ]
                try:
                    reranked = reranker.rerank(query["query"], rerank_docs)
                    order = [
                        rerank_indices[item["index"]]
                        for item in sorted(
                            reranked,
                            key=lambda item: item["relevance_score"],
                            reverse=True,
                        )
                    ]
                    seen = set(order)
                    ranked_indices = order + [i for i in ranked_indices if i not in seen]
                except Exception as exc:  # noqa: BLE001
                    print(f"[rerank] fallback {query['id']}: {exc}", flush=True)
            if args.per_doc_cap > 0:
                selected = []
                seen_in_doc: dict[str, int] = {}
                for passage_index in ranked_indices:
                    doc_id = corpus[passage_index]["doc_id"]
                    if seen_in_doc.get(doc_id, 0) >= args.per_doc_cap:
                        continue
                    selected.append(passage_index)
                    seen_in_doc[doc_id] = seen_in_doc.get(doc_id, 0) + 1
                    if len(selected) >= args.top_k:
                        break
                ranked_indices = selected
            ranked = [corpus[i] for i in ranked_indices[: args.top_k]]
            rank = next(
                (pos for pos, hit in enumerate(ranked, 1) if hit["passage_id"] == gold_id),
                None,
            )
            if doc_rank is None:
                doc_rank = next(
                    (pos for pos, hit in enumerate(ranked, 1) if hit["doc_id"] == gold_doc_id),
                    None,
                )
            hit = rank is not None
            hit1 = rank == 1
            doc_hit = doc_rank is not None and doc_rank <= args.top_k
            gold_answers = query.get("gold_answers") or [query.get("gold_text", "")]
            coverages = [
                answer_coverage(passage["text"], gold_answers) for passage in ranked
            ] if ranked else []
            answer_coverage_at_k = max(coverages) if coverages else 0.0
            answer_hit = answer_coverage_at_k >= args.answer_coverage_threshold
            answer_top1 = bool(coverages) and coverages[0] >= args.answer_coverage_threshold
            hits_at_k += int(hit)
            hits_at_1 += int(hit1)
            doc_hits_at_k += int(doc_hit)
            answer_hits_at_k += int(answer_hit)
            answer_hits_at_1 += int(answer_top1)
            answer_coverage_total += answer_coverage_at_k
            mrr += (1.0 / rank) if rank else 0.0
            details.append(
                {
                    "id": query["id"],
                    "query": query["query"],
                    "gold_passage_id": gold_id,
                    "gold_doc_id": gold_doc_id,
                    "gold_text": query.get("gold_text", ""),
                    "gold_answers": gold_answers,
                    "answer_coverage_at_k": answer_coverage_at_k,
                    "answer_hit": answer_hit,
                    "answer_top1": answer_top1,
                    "rank": rank,
                    "doc_rank": doc_rank,
                    "hit": hit,
                    "top1": hit1,
                    "doc_hit": doc_hit,
                    "top_hits": [
                        {
                            "passage_id": item["passage_id"],
                            "doc_id": item["doc_id"],
                            "title": item["title"],
                            "score": round(float(scores[i]), 4),
                            "text": item["text"][:500],
                        }
                        for i, item in zip(ranked_indices, ranked)
                    ],
                }
            )
            print(
                f"[{index:03d}/{len(queries):03d}] {query['id']} "
                f"rank={rank} doc_rank={doc_rank} query={query['query'][:50]}",
                flush=True,
            )

    total = len(queries)
    summary = {
        "total": total,
        "hit_at_k": hits_at_k,
        "recall_at_k": _ratio(hits_at_k, total),
        "recall_at_1": _ratio(hits_at_1, total),
        "doc_recall_at_k": _ratio(doc_hits_at_k, total),
        "answer_recall_at_k": _ratio(answer_hits_at_k, total),
        "answer_recall_at_1": _ratio(answer_hits_at_1, total),
        "answer_coverage_mean": round(answer_coverage_total / total, 4) if total else 0.0,
        "answer_coverage_threshold": args.answer_coverage_threshold,
        "mrr": round(mrr / total, 4),
        "top_k": args.top_k,
    }
    payload = {
        "meta": {
            "adapter": "dureader_most_related_para_retrieval",
            "scope": "smoke_only",
            "not_full_dureader": True,
            "not_answer_generation": True,
            "not_rouge_eval": True,
            "suite": str(suite_path),
            "suite_sha256": _sha(suite_path),
            "corpus": str(corpus_path),
            "corpus_sha256": _sha(corpus_path),
            "backend": args.backend,
            "retrieval": args.retrieval,
            "fusion": args.fusion if args.retrieval == "hybrid" else None,
            "title_fusion": args.title_fusion or args.retrieval == "two_view",
            "two_view": args.retrieval == "two_view",
            "alpha": args.alpha if args.retrieval == "hybrid" else None,
            "doc_topk": args.doc_topk,
            "per_doc_cap": args.per_doc_cap,
            "rerank_backend": args.rerank_backend,
            "rerank_topk": args.rerank_topk if reranker is not None else 0,
            "batch_size": args.batch_size,
            "embed_batch_size": args.embed_batch_size,
            "embed_workers": args.embed_workers,
            "model": (
                "bm25"
                if args.retrieval == "lexical"
                else (
                    "text-embedding-v4"
                    if args.backend == "dashscope"
                    else ("bge-small-zh-v1.5" if args.backend == "local" else "hash")
                )
            ),
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "notes": [
                "Gold passage = most_related_para of answer_docs[0].",
                "Corpus uses most_related_para from candidate documents, not all paragraphs.",
                "This is a retrieval smoke, not full DuReader and not ROUGE/BLEU.",
            ],
        },
        "summary": summary,
        "details": details,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"written: {out}")


if __name__ == "__main__":
    main()
