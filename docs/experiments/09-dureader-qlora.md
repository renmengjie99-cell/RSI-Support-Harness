# DuReader QLoRA Reader Experiment

## Goal

Test whether small QLoRA supervised fine-tuning improves a local reader for DuReader-style question answering.

## Setup

- Base model: `Qwen2.5-7B-Instruct`.
- Data source: DuReader train split; 4,000 samples (2,000 search + 2,000 zhidao), 5% validation.
- Format: gold passage + 9 distractors shuffled; target is a short JSON answer with citation index.
- Training: 4-bit NF4 QLoRA, r=16, alpha=32, dropout=0.05, 1 epoch, lr=1e-4.

## Results

| Configuration | Both ROUGE-L / BLEU-4 | Search | Zhidao |
|---|---:|---:|---:|
| Qwen14B frozen dev best | 34.87 / 29.64 | 32.68 / 25.73 | 37.26 / 32.37 |
| Qwen7B QLoRA v1 | 39.93 / 36.01 | 38.02 / 33.21 | 42.00 / 39.57 |
| **Qwen7B QLoRA v2 (abstention-enhanced)** | **40.63 / 36.76** | **38.55 / 34.05** | **42.90 / 40.27** |

v2 adds 600 synthetic unanswerable samples and reaches ~99% exact abstention on the synthetic unanswerable check set.

## Limits

- Train/inference candidate distributions differ.
- v2 combines extra data and extra optimization steps; no ablation between them.
- Synthetic unanswerable evaluation is not a real retrieval-failure distribution.
- DuReader test has no local labels; results are dev-only.
- Tied to GPU training environment; adapters are not included in git.
