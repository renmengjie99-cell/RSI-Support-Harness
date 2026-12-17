"""Calibrate the regulations abstention threshold on a dedicated dev set."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import evals.regulations_smoke as r  # noqa: E402

CALIB_QUERIES = ROOT / "evals" / "abstention_calibration.jsonl"
CALIB_CACHE = ROOT / "data" / "regulations" / "queries_abstention_calib.npz"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "evals" / "results" / "abstention_calibration.json"))
    args = ap.parse_args()
    if not os.getenv("DASHSCOPE_API_KEY"):
        raise SystemExit("缺少 DASHSCOPE_API_KEY")

    bank = r.load_query_bank(r.DEFAULT_QUERY_FILE)
    in_scope = [item for item in bank if item["answerable"] and item["split"] == "dev"]
    out_scope = [
        json.loads(line)
        for line in CALIB_QUERIES.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    queries = [item["query"] for item in in_scope] + [item["query"] for item in out_scope]
    embedder = r.OpenAICompatEmbedder()
    articles = r.build_articles()
    texts = [item["text"] for item in articles]
    article_vectors = r.load_vectors(
        embedder,
        texts,
        r.CACHE,
        "article",
    )
    query_vectors = r.load_vectors(embedder, queries, CALIB_CACHE, "abstention-calib")
    top_scores = []
    keywords = []
    specific_keywords = []
    for item, vector in zip(in_scope + out_scope, query_vectors):
        top_scores.append(max(r.cosine(vector, article) for article in article_vectors))
        _, terms = r.phrase_keyword_scores(item["query"], texts, 3, 3, 0.3)
        keywords.append(terms)
        specific_keywords.append(
            [term for term in terms if term not in r.GENERIC_ABSTAIN_TERMS]
        )

    in_scores = top_scores[: len(in_scope)]
    out_scores = top_scores[len(in_scope) :]
    in_keywords = keywords[: len(in_scope)]
    out_keywords = keywords[len(in_scope) :]
    in_specific = specific_keywords[: len(in_scope)]
    out_specific = specific_keywords[len(in_scope) :]
    thresholds = [round(0.50 + i * 0.01, 2) for i in range(31)]
    rows = []
    for threshold in thresholds:
        false_refusal = sum(score < threshold for score in in_scores) / len(in_scores)
        false_answer = sum(score >= threshold for score in out_scores) / len(out_scores)
        rows.append(
            {
                "threshold": threshold,
                "false_refusal": round(false_refusal, 4),
                "false_answer": round(false_answer, 4),
                "balanced_error": round((false_refusal + false_answer) / 2, 4),
            }
        )
    best_balanced = min(rows, key=lambda row: (row["balanced_error"], abs(row["threshold"] - 0.6)))
    feasible = [row for row in rows if row["false_refusal"] <= 0.05 and row["false_answer"] <= 0.05]
    best_feasible = max(feasible, key=lambda row: row["threshold"]) if feasible else None

    no_kw_fr = sum(not terms for terms in in_keywords) / len(in_keywords)
    no_kw_fa = sum(not terms for terms in out_keywords) / len(out_keywords)
    print(
        "specific-keyword abstain:",
        {"false_refusal": round(no_kw_fr, 4), "false_answer": round(no_kw_fa, 4)},
    )

    guarded_rows = []
    for threshold in thresholds:
        false_refusal = sum(
            score < threshold and not terms
            for score, terms in zip(in_scores, in_specific)
        ) / len(in_scores)
        false_answer = sum(
            score >= threshold or len(terms) >= 2
            for score, terms in zip(out_scores, out_specific)
        ) / len(out_scores)
        guarded_rows.append(
            {
                "threshold": threshold,
                "false_refusal": round(false_refusal, 4),
                "false_answer": round(false_answer, 4),
                "balanced_error": round((false_refusal + false_answer) / 2, 4),
            }
        )
    print("guarded threshold sweep:")
    for row in guarded_rows:
        print(row)
    best_guarded = min(
        guarded_rows,
        key=lambda row: (row["balanced_error"], row["threshold"]),
    )
    print("best_guarded:", best_guarded)

    print("in-scope scores/keywords:", [(round(s, 4), k) for s, k in zip(in_scores, in_keywords)])
    print("out-scope scores/keywords:", [(round(s, 4), k) for s, k in zip(out_scores, out_keywords)])
    print(
        "no-keyword rate:",
        round(sum(not k for k in in_keywords) / len(in_keywords), 4),
        round(sum(not k for k in out_keywords) / len(out_keywords), 4),
    )
    print("threshold sweep:")
    for row in rows:
        print(row)
    print("best_balanced:", best_balanced)
    print("best_feasible:", best_feasible)

    payload = {
        "in_scope": [
            {"id": item["id"], "query": item["query"], "top_score": round(score, 6)}
            for item, score in zip(in_scope, in_scores)
        ],
        "out_scope": [
            {"id": item["id"], "query": item["query"], "top_score": round(score, 6)}
            for item, score in zip(out_scope, out_scores)
        ],
        "sweep": rows,
        "best_balanced": best_balanced,
        "best_feasible": best_feasible,
        "specific_keyword_abstain": {
            "false_refusal": round(no_kw_fr, 4),
            "false_answer": round(no_kw_fa, 4),
        },
        "specific_keywords": {
            "in_scope": [
                {"id": item["id"], "keywords": terms}
                for item, terms in zip(in_scope, in_specific)
            ],
            "out_scope": [
                {"id": item["id"], "keywords": terms}
                for item, terms in zip(out_scope, out_specific)
            ],
        },
        "guarded_sweep": guarded_rows,
        "best_guarded": best_guarded,
        "current_min_score": 0.6,
        "notes": [
            "只使用 dev answerable + 新 calib out-of-scope，不使用 test-v1..v6",
            "best_feasible 要求 false_refusal<=5% 且 false_answer<=5%",
        ],
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("written:", out)


if __name__ == "__main__":
    main()
