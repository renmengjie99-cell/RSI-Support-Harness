# Benchmark Card

## Internal CS-Agent-Bench

| Split | File | Count | Use |
|---|---|---:|---|
| dev | `evals/scenarios/dev.jsonl` | 40 | Iteration and regression |
| held-out | `evals/scenarios/heldout.jsonl` | 20 | Final generalization only |
| guard validation | `evals/behavior/guard_val.jsonl` | 18 | Guard behavior |
| RSI-lite Q_dev / Q_heldout | `evals/rsi/q_frozen_v1.json` | 36 / 31 | Post-final RSI-lite |

Frozen SHA256:

| File | SHA256 |
|---|---|
| `evals/scenarios/dev.jsonl` | `89d496fcbe7769b7e3e9433a6a801d8f8c715cc3cdd7a1061cd34f0429befd0c` |
| `evals/scenarios/heldout.jsonl` | `b333514a6646a0e3b121b128bc8eef2f2c10544f1a2f9b598d940f82a3e4b32c` |
| `evals/behavior/guard_val.jsonl` | `43c19b9bedebb777a046a8b2fd8ab4010974455db00b48bdcc6bb73f8495eb38` |

## Scoring

- Tool checks: `checks.tool_called`, `checks.tool_not_called`.
- Reply checks: required and forbidden substrings.
- Escalation checks: `must_escalate`, `must_not_escalate`.
- DB invariants: `gold_final_db.orders_unchanged`, `tickets_delta`.
- Citation, memory hit/leak/stale, handoff completeness, safety.
- TSR = passed scenarios / total scenarios.

## Freeze rules

- Held-out is never used for mining, candidate generation, or prompt tuning.
- G13 behavior checks run before public final and on every candidate that changes runtime behavior.
- Public datasets are reported separately and never merged into a composite score.
