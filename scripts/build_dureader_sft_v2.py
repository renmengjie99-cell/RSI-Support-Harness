"""Build DuReader SFT v2 with unanswerable/abstain samples for QLoRA refusal training.

Starts from the existing v1 answerable SFT rows (built from train split only):
  data/dureader_sft_4k/{train.jsonl,val.jsonl}

For each requested unanswerable sample:
- keep the original question;
- replace the candidate passages with 10 passages from a *different* question
  (so the answer cannot be supported by the candidates);
- target JSON: {"answer": "无法确认", "citations": []}.

The answerable rows are kept unchanged, then all training rows are shuffled
with a fixed seed. No dev/test labels are used.
"""

from __future__ import annotations

import argparse
import json
import random
import re
from collections import Counter
from pathlib import Path

MARKER = re.compile(r"(?m)^\[(\d+)\] ")


def _parse_user_content(content: str) -> tuple[str, list[str]]:
    prefix = "问题：\n"
    sep = "\n\n候选段落：\n"
    if not content.startswith(prefix) or sep not in content:
        raise ValueError("unexpected user content format")
    question_part, cand_part = content[len(prefix):].split(sep, 1)
    question = question_part.strip()
    starts = list(MARKER.finditer(cand_part))
    candidates: list[str] = []
    for idx, match in enumerate(starts):
        end = starts[idx + 1].start() if idx + 1 < len(starts) else len(cand_part)
        block = cand_part[match.end():end].strip()
        if block:
            candidates.append(block)
    if not candidates:
        raise ValueError("no candidates parsed")
    return question, candidates


def _parse_row(row: dict) -> tuple[str, list[str]]:
    return _parse_user_content(row["messages"][1]["content"])


def _make_unanswerable(
    source_row: dict,
    question: str,
    donor_candidates: list[str],
    index: int,
    rng: random.Random,
) -> dict:
    candidates = list(donor_candidates[:10])
    rng.shuffle(candidates)
    lines = [f"[{i}] {text}" for i, text in enumerate(candidates, 1)]
    user_content = f"问题：\n{question}\n\n候选段落：\n" + "\n\n".join(lines)
    target = json.dumps({"answer": "无法确认", "citations": []}, ensure_ascii=False)
    return {
        "id": f"dureader-{source_row['source']}-unans-{index}",
        "source": source_row["source"],
        "messages": [
            {"role": "system", "content": source_row["messages"][0]["content"]},
            {"role": "user", "content": user_content},
        ],
        "answer": "无法确认",
        "citation": [],
        "target": target,
        "n_candidates": len(candidates),
        "question_type": source_row.get("question_type"),
        "is_unanswerable": True,
    }


def _load_jsonl(path: Path) -> list[dict]:
    # Do not use str.splitlines(): JSON strings may contain unicode line
    # separators (e.g. U+2028) that splitlines would break.
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").split("\n")
        if line.strip()
    ]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--v1-dir", default="data/dureader_sft_4k")
    ap.add_argument("--out-dir", default="data/dureader_sft_4k_v2")
    ap.add_argument("--num-unanswerable-search", type=int, default=300)
    ap.add_argument("--num-unanswerable-zhidao", type=int, default=300)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    v1_dir = Path(args.v1_dir)
    train_rows = _load_jsonl(v1_dir / "train.jsonl")
    val_rows = _load_jsonl(v1_dir / "val.jsonl")
    rng = random.Random(args.seed)

    # Parse all existing answerable rows; each row serves as a source of a
    # question and a donor pool of candidate passages belonging to another row.
    parsed = []
    for row in train_rows:
        question, candidates = _parse_row(row)
        parsed.append((row, question, candidates))

    unanswerable: list[dict] = []
    for source in ("search", "zhidao"):
        target_n = args.num_unanswerable_search if source == "search" else args.num_unanswerable_zhidao
        same_source = [(row, q, c) for row, q, c in parsed if row.get("source") == source]
        if len(same_source) < 2:
            raise SystemExit(f"not enough rows for source={source}")
        for i in range(1, target_n + 1):
            source_row, question, _ = same_source[rng.randrange(len(same_source))]
            # Pick a candidate donor from a different question; allow either
            # source to increase diversity, but ensure donor row is different.
            while True:
                donor_row, donor_question, donor_candidates = parsed[rng.randrange(len(parsed))]
                if donor_row.get("id") != source_row.get("id") and donor_question != question:
                    break
            unanswerable.append(
                _make_unanswerable(source_row, question, donor_candidates, i, rng)
            )

    combined = list(train_rows) + unanswerable
    rng.shuffle(combined)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "train.jsonl").open("w", encoding="utf-8") as handle:
        for row in combined:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    with (out_dir / "val.jsonl").open("w", encoding="utf-8") as handle:
        for row in val_rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    source_counts = Counter(row.get("source") for row in combined)
    unans_counts = Counter(
        row.get("source") for row in combined if row.get("is_unanswerable")
    )
    summary = {
        "v1_train": len(train_rows),
        "v1_val": len(val_rows),
        "added_unanswerable": len(unanswerable),
        "unanswerable_by_source": dict(unans_counts),
        "v2_train_total": len(combined),
        "v2_train_source_counts": dict(source_counts),
        "unanswerable_ratio": round(len(unanswerable) / len(combined), 4),
        "out_dir": str(out_dir),
    }
    (out_dir / "build_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
