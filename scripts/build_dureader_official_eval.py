"""Build official-format DuReader prediction/reference JSONL.

Official `utils/dureader_eval.py` expects each line to contain:
  question_id, question_type, answers, yesno_answers, entity_answers
and reference lines additionally contain `source` (search/zhidao).

Local preprocessed dev files use different fields (`answers`, optional
`yesno_answers`, optional `entity_answers`), so this converter fills missing
fields without changing the reference answers.

Usage:
  python scripts/build_dureader_official_eval.py \
    --ref public_data/raw/dureader/DuReader-2.0/data/preprocessed/devset/search.dev.json \
    --suite evals/public/suites/scenarios_public_rag_dureader_smoke100_all.jsonl \
    --pred-result evals/results/dureader_smoke100_reader_top20_long.json \
    --pred-out evals/results/dureader_official_pred_100.jsonl \
    --ref-out evals/results/dureader_official_ref_100.jsonl
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def _load_jsonl(path: Path) -> list[dict]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _normalize_entity_answers(value) -> list[list[str]]:
    if not value:
        return [[]]
    if isinstance(value, list) and value and isinstance(value[0], list):
        return value
    if isinstance(value, list):
        return [[str(item) for item in value]]
    return [[]]


def _infer_yesno(answer: str) -> list[str]:
    compact = (answer or "").strip().lower()
    if compact.startswith(("yes", "是", "对", "可以", "支持")):
        return ["Yes"]
    if compact.startswith(("no", "否", "不是", "不能", "不支持")):
        return ["No"]
    return ["Depends"]


def _reference_record(row: dict, source: str) -> dict:
    question_type = row.get("question_type") or "DESCRIPTION"
    answers = row.get("answers") or []
    if not isinstance(answers, list):
        answers = [str(answers)]
    yesno_answers = row.get("yesno_answers") or []
    if not isinstance(yesno_answers, list):
        yesno_answers = []
    return {
        "question_id": row.get("question_id"),
        "source": source,
        "question_type": question_type,
        "answers": [str(answer) for answer in answers],
        "yesno_answers": [str(item) for item in yesno_answers],
        "entity_answers": _normalize_entity_answers(row.get("entity_answers")),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref", action="append", required=True, help="preprocessed dev JSONL; may repeat")
    ap.add_argument("--suite", default="", help="optional suite JSONL used to select question_ids")
    ap.add_argument("--pred-result", required=True, help="dureader_reader.py result JSON")
    ap.add_argument("--pred-out", default="evals/results/dureader_official_pred.jsonl")
    ap.add_argument("--ref-out", default="evals/results/dureader_official_ref.jsonl")
    args = ap.parse_args()

    suite_rows = _load_jsonl(Path(args.suite)) if args.suite else []
    suite_ids = {str(row.get("question_id")) for row in suite_rows}
    question_meta = {
        str(row.get("question_id")): row for row in suite_rows
    }

    ref_records: dict[str, dict] = {}
    for ref_path in args.ref:
        path = Path(ref_path)
        source = "search" if "search" in path.name else "zhidao"
        for row in _load_jsonl(path):
            qid = str(row.get("question_id"))
            if suite_ids and qid not in suite_ids:
                continue
            ref_records[qid] = _reference_record(row, source)

    reader = json.loads(Path(args.pred_result).read_text(encoding="utf-8"))
    reader_by_qid = {}
    for item in reader.get("details", []):
        meta = question_meta.get(item.get("id", ""))
        if meta is None:
            # The 100-query suite id is dureader-search-<question_id>.
            suffix = str(item.get("id", "")).rsplit("-", 1)[-1]
            meta = question_meta.get(suffix)
        if meta is None:
            continue
        reader_by_qid[str(meta.get("question_id"))] = item

    pred_records = []
    for qid, ref in ref_records.items():
        item = reader_by_qid.get(qid)
        answer = (item or {}).get("answer", "").strip()
        if not answer:
            answer = "无法确认"
        qtype = ref["question_type"]
        pred_records.append(
            {
                "question_id": ref["question_id"],
                "question_type": qtype,
                "answers": [answer],
                "yesno_answers": _infer_yesno(answer) if qtype == "YES_NO" else [],
                "entity_answers": [[]],
            }
        )

    pred_path = Path(args.pred_out)
    ref_path = Path(args.ref_out)
    pred_path.parent.mkdir(parents=True, exist_ok=True)
    ref_path.parent.mkdir(parents=True, exist_ok=True)
    with pred_path.open("w", encoding="utf-8") as handle:
        for record in pred_records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    with ref_path.open("w", encoding="utf-8") as handle:
        for qid in [str(r["question_id"]) for r in pred_records]:
            handle.write(json.dumps(ref_records[qid], ensure_ascii=False) + "\n")

    print(
        json.dumps(
            {
                "reference_records": len(ref_records),
                "prediction_records": len(pred_records),
                "matched_reader_records": len(reader_by_qid),
                "pred": str(pred_path),
                "ref": str(ref_path),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
