"""Build synthetic unanswerable DuReader eval inputs for abstention testing.

For each domain (search / zhidao):
- take the first N queries from the existing held-out 1k BGE-top10 retrieval
  payload (deterministic; N=500 by default);
- replace each query's top_hits with the top_hits of a *different* query
  (offset by N positions in the same held-out file), so the candidate
  passages are unrelated to the asked question;
- keep only id/query/top_hits (no gold fields) and mark synthetic_unanswerable.

The expected behavior is answer == "无法确认" and citations == []. These inputs
are used ONLY for evaluation, never for training.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def _build(src: Path, out: Path, limit: int) -> dict:
    payload = json.loads(src.read_text(encoding="utf-8"))
    details = payload.get("details") or []
    if len(details) < limit * 2:
        raise SystemExit(f"need at least {limit * 2} details in {src}, got {len(details)}")
    items = []
    for i in range(limit):
        q_item = details[i]
        donor = details[(i + limit) % len(details)]
        hits = donor.get("top_hits") or []
        items.append(
            {
                "id": q_item["id"],
                "query": q_item["query"],
                "synthetic_unanswerable": True,
                "top_hits": [
                    {
                        "title": hit.get("title", ""),
                        "text": hit.get("text", ""),
                        "score": hit.get("score"),
                    }
                    for hit in hits
                ],
            }
        )
    out_payload = {
        "meta": {
            "synthetic": True,
            "purpose": "unanswerable_abstention_eval",
            "source_result": str(src),
            "limit": limit,
            "candidate_construction": "top_hits from another query offset by +limit",
        },
        "summary": {"total": len(items)},
        "details": items,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(out_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"out": str(out), "total": len(items), "source": str(src)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--search-result",
        default="evals/results/dureader_search_holdout1k_bge_top10.json",
    )
    ap.add_argument(
        "--zhidao-result",
        default="evals/results/dureader_zhidao_holdout1k_bge_top10.json",
    )
    ap.add_argument(
        "--search-out",
        default="evals/results/dureader_search_holdout1k_unanswerable500_bge_top10.json",
    )
    ap.add_argument(
        "--zhidao-out",
        default="evals/results/dureader_zhidao_holdout1k_unanswerable500_bge_top10.json",
    )
    ap.add_argument("--limit-per-domain", type=int, default=500)
    args = ap.parse_args()

    r1 = _build(Path(args.search_result), Path(args.search_out), args.limit_per_domain)
    r2 = _build(Path(args.zhidao_result), Path(args.zhidao_out), args.limit_per_domain)
    print(json.dumps({"search": r1, "zhidao": r2}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
