"""Build DuReader SFT samples from train split only (no dev/test).

For each sampled training question:
- use the 5 candidate documents' paragraphs to build a top-K candidate list;
- ensure the gold passage (answer_docs[0] + most_related_para) is included;
- shuffle candidates and record the gold candidate index as citation;
- use one reference answer (shortest non-empty answer, capped) as the target;
- emit the exact relaxed-reader system/user prompt used at inference.

Outputs JSONL with fields: id, source, messages (system+user), answer, citation, candidates.
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

INSTRUCTION = (
    "你是中文问答阅读器。只根据给定的候选段落回答，不要使用外部知识。"
    "优先从候选段落中找出最相关的事实并给出明确、简洁的最终结论，不要编造。"
    "只有在候选段落完全没有相关信息时才写“无法确认”，citations 为空。"
    '只输出 JSON：{"answer":"...","citations":[1,2]}。'
    "citations 是直接支持答案的候选编号，最多 2 个。"
)


def _valid_row(row: dict) -> bool:
    if not str(row.get("question") or "").strip():
        return False
    answers = [str(a).strip() for a in (row.get("answers") or []) if str(a).strip()]
    if not answers or not row.get("documents"):
        return False
    docs = row["documents"]
    if not isinstance(docs, list) or not docs:
        return False
    answer_docs = row.get("answer_docs") or []
    if not answer_docs or not isinstance(answer_docs, list):
        return False
    try:
        doc_index = int(answer_docs[0])
    except (TypeError, ValueError):
        return False
    if not (0 <= doc_index < len(docs)):
        return False
    doc = docs[doc_index]
    paras = doc.get("paragraphs") or []
    if not paras:
        return False
    try:
        para_index = int(doc.get("most_related_para", 0))
    except (TypeError, ValueError):
        para_index = 0
    if not (0 <= para_index < len(paras)):
        return False
    return bool(str(paras[para_index] or "").strip())


def _build_sample(row: dict, source: str, rng: random.Random, max_candidates: int, max_answer_chars: int) -> dict:
    question = str(row.get("question") or "").strip()
    answers = [str(a).strip() for a in (row.get("answers") or []) if str(a).strip()]
    answer = min(answers, key=len)
    if len(answer) > max_answer_chars:
        answer = answer[:max_answer_chars].rstrip()
    docs = row.get("documents") or []
    doc_index = int(row["answer_docs"][0])
    gold_doc = docs[doc_index]
    paras = gold_doc.get("paragraphs") or []
    para_index = int(gold_doc.get("most_related_para", 0))
    if not (0 <= para_index < len(paras)):
        para_index = 0
    gold = {
        "title": str(gold_doc.get("title") or "").strip(),
        "text": str(paras[para_index] or "").strip(),
        "is_gold": True,
    }

    pool = []
    for di, doc in enumerate(docs):
        title = str(doc.get("title") or "").strip()
        for pi, para in enumerate(doc.get("paragraphs") or []):
            text = str(para or "").strip()
            if not text:
                continue
            if di == doc_index and pi == para_index:
                continue
            pool.append({"title": title, "text": text, "is_gold": False})
    rng.shuffle(pool)
    candidates = [gold] + pool[: max(0, max_candidates - 1)]
    if len(candidates) > 1:
        rng.shuffle(candidates)
    gold_positions = [i for i, c in enumerate(candidates, 1) if c["is_gold"]]
    citation = [gold_positions[0]] if gold_positions else []
    lines = []
    for idx, cand in enumerate(candidates, 1):
        text = (cand["title"] + "\n" + cand["text"])[:700]
        lines.append(f"[{idx}] {text}")
    user_content = f"问题：\n{question}\n\n候选段落：\n" + "\n\n".join(lines)
    target = json.dumps({"answer": answer, "citations": citation}, ensure_ascii=False)
    return {
        "id": f"dureader-{source}-{row.get('question_id', '')}",
        "source": source,
        "messages": [
            {"role": "system", "content": INSTRUCTION},
            {"role": "user", "content": user_content},
        ],
        "answer": answer,
        "citation": citation,
        "target": target,
        "n_candidates": len(candidates),
        "question_type": row.get("question_type"),
    }


def _sample_source(path: Path, limit: int, source: str, seed: int, max_candidates: int, max_answer_chars: int) -> list[dict]:
    rng = random.Random(seed)
    samples = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if not _valid_row(row):
                continue
            samples.append(_build_sample(row, source, rng, max_candidates, max_answer_chars))
            if len(samples) >= limit:
                break
    return samples


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--search-train", default="public_data/raw/dureader/DuReader-2.0/data/preprocessed/trainset/search.train.json")
    ap.add_argument("--zhidao-train", default="public_data/raw/dureader/DuReader-2.0/data/preprocessed/trainset/zhidao.train.json")
    ap.add_argument("--limit-search", type=int, default=2000)
    ap.add_argument("--limit-zhidao", type=int, default=2000)
    ap.add_argument("--out-dir", default="data/dureader_sft_4k")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--max-candidates", type=int, default=10)
    ap.add_argument("--max-answer-chars", type=int, default=300)
    ap.add_argument("--val-ratio", type=float, default=0.05)
    args = ap.parse_args()

    rows = []
    rows.extend(_sample_source(Path(args.search_train), args.limit_search, "search", args.seed, args.max_candidates, args.max_answer_chars))
    rows.extend(_sample_source(Path(args.zhidao_train), args.limit_zhidao, "zhidao", args.seed + 1, args.max_candidates, args.max_answer_chars))
    rng = random.Random(args.seed)
    rng.shuffle(rows)
    val_n = int(len(rows) * args.val_ratio)
    val_rows = rows[:val_n]
    train_rows = rows[val_n:]

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, items in (("train.jsonl", train_rows), ("val.jsonl", val_rows)):
        with (out_dir / name).open("w", encoding="utf-8") as handle:
            for item in items:
                handle.write(json.dumps(item, ensure_ascii=False) + "\n")
    print(
        json.dumps(
            {
                "total": len(rows),
                "train": len(train_rows),
                "val": len(val_rows),
                "search": sum(1 for r in rows if r["source"] == "search"),
                "zhidao": sum(1 for r in rows if r["source"] == "zhidao"),
                "out_dir": str(out_dir),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
