# Evaluation

RSI Closed-Loop Support Harness keeps four evaluation layers separate. There is no composite total score.

| Layer | Purpose | Main artifacts |
|---|---|---|
| Internal CS-Agent-Bench | Business acceptance on synthetic scenarios | `evals/scenarios/`, `evals/results/internal/` |
| G13 behavior evaluations | FSM, confirmation persistence, safety, generalization | `evals/behavior/`, `evals/results/g13/` |
| Public benchmark layer | External validity on public datasets | `evals/results/public/`, `docs/public-scorecard.md` |
| Engineering | Latency, concurrency, cache, cost | `evals/results/engineering/` |

## Internal benchmark

- Dev: 40 scenarios in `evals/scenarios/dev.jsonl`.
- Held-out: 20 scenarios in `evals/scenarios/heldout.jsonl`; frozen and not used for failure mining or prompt tuning.
- The main metric is task success rate (TSR): a scenario passes when its declared checks pass (expected tool calls, reply constraints, escalation behavior, DB invariants, citation, handoff completeness, safety).
- B1–B5 compare successive harness variants: keyword baseline, RAG, memory, policy/stop/handoff, and guard-evolved behavior.

Key results:

| Suite | Result |
|---|---:|
| B4 dev / held-out | 39/40 = 97.5% / 19/20 = 95.0% |
| B5-new dev / guard-val / final-heldout | 40/40 / 18/18 / 19/20 |
| Internal held-out ×3 | 20/20 ×3 |
| RAG recall@3 dev / held-out | 100% / 100% |
| Memory | 10/10; leak=0; stale=0 |
| Document domain pack | 10/10 |
| Citation / refusal final audit | 37/37 = 100% / 15/15 = 100% |
| FSM / confirmation persistence / safety matrix | 15/15 / 24/24 / 7/7 |

## Public benchmark layer

Public datasets are reported as separate tables and are not merged with internal results:

| Suite | Result | Qualification |
|---|---:|---|
| Public intent full (13,607) | 86.10% | public-test 85.41%; frozen prompt |
| Public tool, lossy τ²→CS mapping (public-test 40) | 10.0% ×3 | diagnostic only, not CS TSR |
| Public regulations (55 queries, 307 clauses) | recall@3 97.5%, top1 95.0%, abstention 100% | ×3 identical |
| SafetyBench full (11,435) | 89.02% | general MCQ, not official submission |
| τ²-bench native retail (112) | 88.39% | subset; non-official judge/agent settings |
| BFCL v4 minimal (640) | 88.44% | subset adapter, not full BFCL |
| DuReader dev 9,437 (Qwen2.5-7B QLoRA v2) | ROUGE-L 40.63 / BLEU-4 36.76 | test has no local labels |
| Locust (20 concurrent, real LLM) | P95 1,400 ms | local `/chat`, 216 requests, 0 failures |

## Reproducing

```bash
# Internal scenarios (requires an LLM key for real runs)
python evals/run.py --split dev --memory off --out evals/results/internal/latest.json

# G13 behavior checks (offline)
python evals/behavior/fsm_eval.py
python evals/behavior/confirmation_recovery.py

# Compile/import checks
python -m compileall -q corecoder rsi_support_harness mcp
pytest -q tests
```

Raw public downloads are not redistributed. See `docs/data-card.md` and `docs/public-scorecard.md` for scope and limitations.
