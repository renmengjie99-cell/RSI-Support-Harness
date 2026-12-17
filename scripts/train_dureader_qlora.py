"""QLoRA SFT for Qwen2.5-7B-Instruct on DuReader train SFT data.

Designed for the isolated GPU environment:
  PYTHONPATH=$HOME/qwen_ft_pkgs:... python scripts/train_dureader_qlora.py ...

Uses 4-bit NF4 quantization, LoRA adapters, and a simple custom training loop
so it works without trl. Only trains on DuReader train-split samples.
"""

from __future__ import annotations

import argparse
import json
import math
import time
from pathlib import Path

import torch
from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
from torch.utils.data import DataLoader, Dataset
from transformers import (
    AutoModelForCausalLM,
    AutoTokenizer,
    BitsAndBytesConfig,
    get_cosine_schedule_with_warmup,
)


class SFTDataset(Dataset):
    def __init__(self, path: Path, tokenizer, max_length: int, max_samples: int = 0):
        self.rows = []
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                self.rows.append(json.loads(line))
                if max_samples and len(self.rows) >= max_samples:
                    break
        self.tokenizer = tokenizer
        self.max_length = max_length
        self.eos = tokenizer.eos_token or ""

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, index):
        row = self.rows[index]
        messages = row["messages"]
        prompt_text = self.tokenizer.apply_chat_template(
            messages, tokenize=False, add_generation_prompt=True
        )
        target_text = row["target"] + self.eos
        prompt_ids = self.tokenizer(prompt_text, add_special_tokens=False)["input_ids"]
        target_ids = self.tokenizer(target_text, add_special_tokens=False)["input_ids"]
        # Always preserve the complete target; truncate prompt from the right
        # so labels never become all -100 (which would produce NaN loss).
        if len(target_ids) >= self.max_length:
            target_ids = target_ids[: self.max_length - 1]
        budget = self.max_length - len(target_ids)
        if len(prompt_ids) > budget:
            prompt_ids = prompt_ids[:budget]
        input_ids = prompt_ids + target_ids
        labels = [-100] * len(prompt_ids) + target_ids
        return {
            "input_ids": torch.tensor(input_ids, dtype=torch.long),
            "labels": torch.tensor(labels, dtype=torch.long),
            "attention_mask": torch.ones(len(input_ids), dtype=torch.long),
        }


def collate_batch(batch, pad_id: int):
    max_len = max(item["input_ids"].numel() for item in batch)
    input_ids, labels, masks = [], [], []
    for item in batch:
        pad_len = max_len - item["input_ids"].numel()
        input_ids.append(torch.nn.functional.pad(item["input_ids"], (0, pad_len), value=pad_id))
        labels.append(torch.nn.functional.pad(item["labels"], (0, pad_len), value=-100))
        masks.append(torch.nn.functional.pad(item["attention_mask"], (0, pad_len), value=0))
    return {
        "input_ids": torch.stack(input_ids),
        "labels": torch.stack(labels),
        "attention_mask": torch.stack(masks),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--train-file", required=True)
    ap.add_argument("--model", default="/home/renmengjie/models/Qwen2.5-7B-Instruct")
    ap.add_argument("--output-dir", default="/home/renmengjie/dureader/qwen7b_dureader_qlora")
    ap.add_argument("--epochs", type=int, default=1)
    ap.add_argument("--max-samples", type=int, default=0)
    ap.add_argument("--max-length", type=int, default=1536)
    ap.add_argument("--grad-accum", type=int, default=8)
    ap.add_argument("--batch-size", type=int, default=1)
    ap.add_argument("--lr", type=float, default=1e-4)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--r", type=int, default=16)
    ap.add_argument("--lora-alpha", type=int, default=32)
    ap.add_argument("--lora-dropout", type=float, default=0.05)
    ap.add_argument("--save-every-steps", type=int, default=0)
    ap.add_argument("--log-every", type=int, default=10)
    args = ap.parse_args()

    torch.manual_seed(args.seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(args.seed)

    device = "cuda" if torch.cuda.is_available() else "cpu"
    tokenizer = AutoTokenizer.from_pretrained(args.model, trust_remote_code=True)
    if tokenizer.pad_token_id is None:
        tokenizer.pad_token = tokenizer.eos_token
    tokenizer.padding_side = "right"

    quant_config = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_use_double_quant=True,
        bnb_4bit_compute_dtype=torch.bfloat16,
    )
    model = AutoModelForCausalLM.from_pretrained(
        args.model,
        quantization_config=quant_config,
        torch_dtype=torch.bfloat16,
        device_map="auto",
        trust_remote_code=True,
    )
    model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
    if hasattr(model, "config"):
        model.config.use_cache = False
    lora_config = LoraConfig(
        r=args.r,
        lora_alpha=args.lora_alpha,
        lora_dropout=args.lora_dropout,
        bias="none",
        task_type="CAUSAL_LM",
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
    )
    model = get_peft_model(model, lora_config)
    model.print_trainable_parameters()

    dataset = SFTDataset(Path(args.train_file), tokenizer, args.max_length, args.max_samples)
    loader = DataLoader(
        dataset,
        batch_size=args.batch_size,
        shuffle=True,
        collate_fn=lambda batch: collate_batch(batch, tokenizer.pad_token_id),
    )
    trainable = [p for p in model.parameters() if p.requires_grad]
    optimizer = torch.optim.AdamW(trainable, lr=args.lr, weight_decay=0.01)
    steps_per_epoch = math.ceil(len(loader) / args.grad_accum)
    total_steps = max(1, steps_per_epoch * args.epochs)
    scheduler = get_cosine_schedule_with_warmup(
        optimizer, num_warmup_steps=max(1, int(total_steps * 0.03)), num_training_steps=total_steps
    )

    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    log = {
        "args": vars(args),
        "train_samples": len(dataset),
        "steps_per_epoch": steps_per_epoch,
        "total_steps": total_steps,
        "started_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    (out_dir / "train_meta.json").write_text(json.dumps(log, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    model.train()
    started = time.time()
    global_step = 0
    micro = 0
    samples_seen = 0
    interval_loss = 0.0
    interval_micro = 0
    optimizer.zero_grad(set_to_none=True)
    for epoch in range(args.epochs):
        for batch in loader:
            batch = {k: v.to(device) for k, v in batch.items()}
            outputs = model(**batch)
            raw_loss = outputs.loss
            interval_loss += float(raw_loss.detach().cpu())
            interval_micro += 1
            loss = raw_loss / args.grad_accum
            loss.backward()
            micro += 1
            samples_seen += batch["input_ids"].shape[0]
            if micro % args.grad_accum == 0 or micro == len(loader):
                torch.nn.utils.clip_grad_norm_(trainable, 1.0)
                optimizer.step()
                scheduler.step()
                optimizer.zero_grad(set_to_none=True)
                global_step += 1
                if global_step % args.log_every == 0 or global_step == total_steps:
                    elapsed = time.time() - started
                    avg_loss = interval_loss / max(1, interval_micro)
                    print(
                        f"[train] epoch={epoch+1} step={global_step}/{total_steps} "
                        f"samples={samples_seen}/{len(dataset)} loss={avg_loss:.4f} "
                        f"elapsed={elapsed:.1f}s",
                        flush=True,
                    )
                    interval_loss = 0.0
                    interval_micro = 0
                if args.save_every_steps and global_step % args.save_every_steps == 0:
                    ckpt = out_dir / f"checkpoint-{global_step}"
                    ckpt.mkdir(parents=True, exist_ok=True)
                    model.save_pretrained(ckpt)
                    tokenizer.save_pretrained(ckpt)
                    print(f"[train] saved {ckpt}", flush=True)
        print(f"[train] epoch {epoch+1} finished elapsed={time.time()-started:.1f}s", flush=True)

    model.save_pretrained(out_dir)
    tokenizer.save_pretrained(out_dir)
    log["finished_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    log["elapsed_s"] = round(time.time() - started, 2)
    log["final_step"] = global_step
    (out_dir / "train_meta.json").write_text(json.dumps(log, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"written {out_dir} elapsed={time.time()-started:.1f}s", flush=True)


if __name__ == "__main__":
    main()
