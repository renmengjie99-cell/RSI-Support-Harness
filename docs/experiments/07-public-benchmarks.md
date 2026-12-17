# Public Benchmark Layer

## Principle

Public datasets provide external validity checks for capability slices. They are reported separately from the internal business benchmark and are never merged into a composite score.

## Suites and results

| Suite | Scope | Result |
|---|---|---:|
| Public intent full | 13,607 (CLINC150 + MASSIVE zh-CN) | 86.10%; public-test 85.41% |
| Public tool ×3 | public-test 40, lossy τ²→CS mapping | 10.0% each run |
| Public regulations ×3 | 55 queries, 307 clauses | recall@3 97.5%, top1 95.0%, abstention 100% |
| SafetyBench full | 11,435 MCQ | 89.02% |
| τ² native retail | 112 tasks | 88.39% |
| BFCL v4 minimal | 640 tasks | 88.44% |
| DuReader dev | 9,437 | QLoRA v2: ROUGE-L 40.63 / BLEU-4 36.76 |
| Locust load | 20 concurrent, 20 s, real LLM | 216 requests, 0 failures, P95 1,400 ms |

## Findings

- Public intent full exposed a drop relative to a capped 400-sample smoke (86.10% vs 91.75%), showing the risk of small-sample optimism.
- Lossy τ²→CS tool mapping is a diagnostic only: the mapping turns most tasks into expected escalation, so it cannot be reported as true tool success.
- Native τ² retail adapter is more meaningful but still uses non-official agent/user/judge settings and should not be presented as an official leaderboard entry.
- SafetyBench full is much lower than a small smoke set, reinforcing the need for full-suite reporting.

## Limits

- Several suites are subsets or smoke checks.
- DuReader test has no local labels.
- Public-test is recorded, not tuned on.
