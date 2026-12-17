"""BGE cross-encoder reranker for DuReader top-N candidates.

Run on a GPU host in an isolated environment, e.g.:

  CUDA_VISIBLE_DEVICES=2 python evals/dureader_bge_rerank.py \
    --result evals/results/dureader_search1k_dense_top50.json \
    --model /home/renmengjie/models/bge-reranker-v2-m3 \
    --top-n 50 --keep 8 \
    --out evals/results/dureader_search1k_bge_top8.json

The output keeps the same schema as dureader_rag.py, so dureader_reader.py can
consume it directly.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import torch
from transformers import AutoModelForSequenceClassification, AutoTokenizer


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    ap.add_argument("--model", default="/home/renmengjie/models/bge-reranker-v2-m3")
    ap.add_argument("--top-n", type=int, default=50)
    ap.add_argument("--keep", type=int, default=8)
    ap.add_argument("--batch-size", type=int, default=32)
    ap.add_argument("--max-length", type=int, default=512)
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    device = torch.device(args.device if torch.cuda.is_available() else "cpu")
    tokenizer = AutoTokenizer.from_pretrained(args.model, trust_remote_code=True)
    model = AutoModelForSequenceClassification.from_pretrained(
        args.model, trust_remote_code=True
    ).to(device).eval()

    payload = json.loads(Path(args.result).read_text(encoding="utf-8"))
    details = payload["details"]
    for index, item in enumerate(details, 1):
        hits = (item.get("top_hits") or [])[: args.top_n]
        if not hits:
            continue
        pairs = [
            (
                item["query"],
                f"{hit.get('title', '')}\n{hit.get('text', '')}",
            )
            for hit in hits
        ]
        scores = []
        with torch.inference_mode():
            for start in range(0, len(pairs), args.batch_size):
                batch = pairs[start : start + args.batch_size]
                encoded = tokenizer(
                    [query for query, _ in batch],
                    [passage for _, passage in batch],
                    padding=True,
                    truncation=True,
                    max_length=args.max_length,
                    return_tensors="pt",
                )
                encoded = {key: value.to(device) for key, value in encoded.items()}
                logits = model(**encoded).logits.squeeze(-1)
                scores.extend(logits.detach().cpu().float().tolist())
        order = sorted(range(len(hits)), key=lambda i: scores[i], reverse=True)
        selected = []
        for i in order[: args.keep]:
            hit = dict(hits[i])
            hit["dense_score"] = hit.get("score")
            hit["bge_rerank_score"] = round(float(scores[i]), 6)
            selected.append(hit)
        item["top_hits"] = selected
        item["bge_rerank_model"] = args.model
        if index % 50 == 0 or index == 1 or index == len(details):
            print(f"[{index}/{len(details)}] reranked", flush=True)

    payload.setdefault("meta", {})
    payload["meta"] = dict(payload["meta"])
    payload["meta"]["reranker"] = "bge-reranker-v2-m3"
    payload["meta"]["rerank_top_n"] = args.top_n
    payload["meta"]["rerank_keep"] = args.keep
    payload["meta"]["generated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"written: {out}")


if __name__ == "__main__":
    main()
