"""Local HF reader for DuReader retrieval results.

Designed for the isolated GPU environment on node01. It follows the same
long-prompt reader protocol as dureader_reader.py but calls a local
Qwen-style chat model instead of the DeepSeek API.

Example:
  CUDA_VISIBLE_DEVICES=2 python evals/dureader_local_reader.py \
    --result evals/results/dureader_search1k_bge_top10.json \
    --suite evals/public/suites/scenarios_public_rag_dureader_search1k_all.jsonl \
    --model ~/models/Qwen2.5-14B-Instruct \
    --out evals/results/dureader_search1k_qwen14b_reader.json
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer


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
        # Recover answer/citations from slightly truncated JSON instead of
        # leaking the whole raw object into the evaluated answer string.
        match = re.search(r'"answer"\s*:\s*"((?:[^"\\]|\\.)*)', text, re.S)
        if match:
            raw_answer = match.group(1)
            try:
                answer = json.loads(f'"{raw_answer}"')
            except ValueError:
                answer = (
                    raw_answer.replace('\\"', '"')
                    .replace("\\n", "\n")
                    .replace("\\\\", "\\")
                )
        else:
            match = re.search(
                r'"answer"\s*:\s*([^,]*?)(?:,\s*"citations"|\s*$)', text, re.S
            )
            if not match:
                return text, [], ""
            answer = match.group(1).strip().strip('"')
        citations = []
        cit_match = re.search(r'"citations"\s*:\s*\[([^\]]*)\]', text, re.S)
        if cit_match:
            for piece in cit_match.group(1).split(","):
                piece = piece.strip().strip('"')
                if piece.isdigit() and 1 <= int(piece) <= count:
                    citations.append(int(piece))
        return answer.strip(), sorted(set(citations)), ""


def _messages(query: str, hits: list[dict], prompt_variant: str = "default") -> list[dict]:
    lines = []
    for index, hit in enumerate(hits, 1):
        text = (hit.get("title", "") + "\n" + hit.get("text", ""))[:700]
        lines.append(f"[{index}] {text}")
    if prompt_variant == "relaxed":
        instruction = (
            "你是中文问答阅读器。只根据给定的候选段落回答，不要使用外部知识。"
            "优先从候选段落中找出最相关的事实并给出明确、简洁的最终结论，不要编造。"
            "只有在候选段落完全没有相关信息时才写“无法确认”，citations 为空。"
            '只输出 JSON：{"answer":"...","citations":[1,2]}。'
            "citations 是直接支持答案的候选编号，最多 2 个。"
        )
    else:
        instruction = (
            "你是中文问答阅读器。只根据给定的候选段落回答，不要使用外部知识。"
            "给出最终结论和必要的关键事实，不要编造。"
            "如果候选段落不足以回答，answer 写“无法确认”，citations 为空。"
            '只输出 JSON：{"answer":"...","citations":[1,2]}。'
            "citations 是直接支持答案的候选编号，最多 2 个。"
        )
    return [
        {"role": "system", "content": instruction},
        {"role": "user", "content": f"问题：\n{query}\n\n候选段落：\n" + "\n\n".join(lines)},
    ]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    ap.add_argument("--suite", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--top-n", type=int, default=10)
    ap.add_argument("--batch-size", type=int, default=4)
    ap.add_argument("--max-new-tokens", type=int, default=128)
    ap.add_argument("--max-length", type=int, default=4096)
    ap.add_argument("--num-shards", type=int, default=1)
    ap.add_argument("--shard-index", type=int, default=0)
    ap.add_argument("--limit", type=int, default=0, help="if >0, only process the first N items")
    ap.add_argument("--prompt-variant", choices=["default", "relaxed"], default="default")
    ap.add_argument("--adapter", default="", help="optional PEFT LoRA adapter directory")
    args = ap.parse_args()
    if args.num_shards < 1 or not 0 <= args.shard_index < args.num_shards:
        raise SystemExit("invalid --num-shards/--shard-index")

    device = "cuda" if torch.cuda.is_available() else "cpu"
    tokenizer = AutoTokenizer.from_pretrained(args.model, trust_remote_code=True)
    if tokenizer.pad_token_id is None:
        tokenizer.pad_token = tokenizer.eos_token
    tokenizer.padding_side = "left"
    model = AutoModelForCausalLM.from_pretrained(
        args.model,
        torch_dtype=torch.bfloat16,
        device_map="auto",
        trust_remote_code=True,
    )
    if args.adapter:
        from peft import PeftModel
        model = PeftModel.from_pretrained(model, args.adapter)
    model = model.eval()

    payload = json.loads(Path(args.result).read_text(encoding="utf-8"))
    suite = {row["id"]: row for row in _load_jsonl(Path(args.suite))}
    all_items = payload["details"]
    if args.limit > 0:
        all_items = all_items[: args.limit]
    if args.num_shards > 1:
        start_i = len(all_items) * args.shard_index // args.num_shards
        end_i = len(all_items) * (args.shard_index + 1) // args.num_shards
        items = all_items[start_i:end_i]
    else:
        items = all_items
    details = []
    for start in range(0, len(items), args.batch_size):
        batch_items = items[start : start + args.batch_size]
        prompts = [
            tokenizer.apply_chat_template(
                _messages(
                    item["query"],
                    (item.get("top_hits") or [])[: args.top_n],
                    args.prompt_variant,
                ),
                tokenize=False,
                add_generation_prompt=True,
            )
            for item in batch_items
        ]
        encoded = tokenizer(
            prompts,
            padding=True,
            truncation=True,
            max_length=args.max_length,
            return_tensors="pt",
        )
        encoded = {key: value.to(model.device) for key, value in encoded.items()}
        with torch.inference_mode():
            generated = model.generate(
                **encoded,
                max_new_tokens=args.max_new_tokens,
                do_sample=False,
                pad_token_id=tokenizer.pad_token_id,
            )
        prompt_len = encoded["input_ids"].shape[1]
        for item, output_ids in zip(batch_items, generated):
            text = tokenizer.decode(output_ids[prompt_len:], skip_special_tokens=True)
            # Some tokenizers keep the prompt length inside the generated ids;
            # strip it defensively if present.
            answer, citations, evidence = _parse_output(text, args.top_n)
            details.append(
                {
                    "id": item["id"],
                    "query": item["query"],
                    "answer": answer,
                    "evidence": evidence,
                    "citations": citations,
                    "raw_output": text[:1000],
                    "top_hits": (item.get("top_hits") or [])[: args.top_n],
                }
            )
        print(
            f"[{min(start + args.batch_size, len(items))}/{len(items)}] generated",
            flush=True,
        )

    out_payload = dict(payload)
    out_payload["details"] = details
    out_payload.setdefault("meta", {})
    out_payload["meta"] = dict(out_payload["meta"])
    out_payload["meta"]["reader_model"] = args.model
    out_payload["meta"]["reader_scope"] = "local_hf_reader"
    out_payload["meta"]["adapter"] = args.adapter
    out_payload["meta"]["prompt_variant"] = args.prompt_variant
    out_payload["meta"]["num_shards"] = args.num_shards
    out_payload["meta"]["shard_index"] = args.shard_index
    out_payload["meta"]["generated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(out_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"written: {out}")


if __name__ == "__main__":
    main()
