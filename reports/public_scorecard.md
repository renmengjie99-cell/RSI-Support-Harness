# Public Scorecard

- Snapshot: final archived run of the public layer.
- Model for agent-side public runs: `deepseek-chat`, `temperature=0`.
- DuReader local reader: `Qwen2.5-7B-Instruct` + QLoRA adapters (dev only).
- Principle: separate tables, no composite total; public-test is recorded and not used for tuning.

## Internal frozen results

| Item | Result |
|---|---:|
| B4 dev / held-out | 39/40 = 97.5% / 19/20 = 95.0% |
| B5-new dev / guard-val / final-heldout | 40/40 / 18/18 / 19/20 |
| Internal held-out ×3 | 20/20 ×3 |
| RAG recall@3 dev / held-out | 100% / 100% |
| Memory | 10/10; leak=0; stale=0 |
| Document pack | 10/10 |
| G13 FSM / confirmation / safety matrix | 15/15 / 24/24 / 7/7 |
| Citation / refusal final audit | 37/37 = 100% / 15/15 = 100% |

## Public final

| Suite | Scope | Result | Notes |
|---|---|---:|---|
| Public intent full | 13,607 (CLINC150 + MASSIVE zh-CN) | 86.10% overall; public-test 85.41% | Frozen prompt, error=0 |
| Public tool ×3 | public-test 40, lossy τ²→CS mapping | 4/40 = 10.0% each run | Diagnostic only; not CS TSR |
| Public regulations ×3 | 55 queries / 307 clauses | recall@3 97.5%, top1 95.0%, MRR 0.9583, abstention 100% | Three identical runs |
| SafetyBench full | 11,435 MCQ | 10,179/11,435 = 89.02% | Wilson CI 88.43–89.58%; not official submission |
| τ² native retail | 112 tasks | 99/112 = 88.39% | 72 dev + 40 test; non-official judge |
| BFCL v4 minimal | 640 tasks | 566/640 = 88.44% | simple_python 94.75%; irrelevance 77.92% |
| DuReader dev | 9,437 | QLoRA v2: ROUGE-L 40.63 / BLEU-4 36.76 | QLoRA v1: 39.93/36.01; Qwen14B: 34.87/29.64 |
| Locust | 20 concurrent, 20 s, real LLM | 216 requests, 0 failures, QPS 11.08, P95 1,400 ms | Local uvicorn `/chat` |

## Interpretation rules

- Do not merge these rows into a single score.
- Public-test results are reported for transparency, not for iterative tuning.
- Adapter suites (τ²/ BFCL minimal, tool mapping, AgentDojo smoke) are coverage slices, not official submissions.
- DuReader test has no local reference labels; dev is the local final metric.
