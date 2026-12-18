# RSI-lite (Post-final)

## What it is

RSI-lite is a controlled, auditable subset of recursive self-improvement for agent skills. Only the meta-skill's diagnosis/proposal/reviewer instructions, references, and budget are editable. Scoring, gates, frozen datasets, and evaluation runners stay read-only and hash-checked.

It is **not** full RSI / Skill∞: the meta layer does not rewrite its own scripts, review logic, or selection code.

## Protocol

- `Q_dev`: 36 training tasks across 3 groups; meta may iterate on them.
- `Q_heldout`: 31 frozen tasks; one-shot evaluation with M1, no further tuning.
- Seeds: generic/empty policies that start weaker than the full retail policy.
- Gates: G-A headroom precheck, G-B M0 reproduces baseline, G-C meta improvement on Q_dev, G-D held-out check.

## Results

| Stage | Result |
|---|---|
| G-A | Borderline pass: 6/6 groups, 67 frozen tasks, 13 repairable failures |
| M0 on Q_dev | 32/36, equal to baseline 32/36 (G-B pass) |
| M1 candidate m1c2 on Q_dev | 32/36, equal to M0; G-C numerical gate pass, 1 regression |
| M1 one-shot on Q_heldout | seed 22/31 → 27/31 (+5); baseline 27/31; held-out gap -0.3334 |
| Decision | G-D PASS → **RETAIN_M1** |

M1 ties the baseline and does not exceed it. Treat this as a demonstration of a controlled process, not evidence that meta-skill optimization beats the full policy.

## Artifacts

- `evals/rsi/q_frozen_v1.json`
- `evals/rsi/retail_dev_pool_200.json`
- `evals/results/post_final/rsi_lite/`
- `rsi_support_harness/evolve/meta_evolve.py`, `run_stage_c.py`, `run_stage_d.py`, `meta_skill/`

## Limitations

- Small held-out set (31 tasks); synthetic supplement is not an independent distribution.
- Strict single-seed precheck is borderline; reviewer accepted all candidates, so reviewer precision is unknown.
- M1 has one Q_dev regression and does not exceed the full policy baseline.
- Cost is a fallback token estimate (~$1.27 for Stages B+C+D vs $5 cap); API billing is authoritative.
