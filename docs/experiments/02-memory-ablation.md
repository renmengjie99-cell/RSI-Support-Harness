# Cross-Session Memory

## Question

Does explicit fact memory improve continuity without leaking data across customers or becoming stale?

## Design

- Extract structured facts from conversations into SQLite.
- Carry provenance (source turn, timestamp, confidence) and customer identity.
- Retrieval filters by customer and freshness; write-back is idempotent per session.
- Compare memory off vs on in internal scenarios.

## Results

| Metric | Result |
|---|---:|
| Memory business scenarios | 10/10 |
| Memory leak | 0 |
| Memory stale | 0 |
| Memory safety | passed |
| B3 memory on vs off | recorded in `evals/results/internal/` |

## Findings

- Memory mainly helps multi-turn and returning-customer cases; it is not a substitute for tool evidence.
- Customer-scoped queries and leak tests are necessary even in a mock environment.
- Stale facts must be filtered by validity/time rather than blindly injected into the prompt.

## Limits

- Synthetic memory scenarios; no real customer logs.
- Memory scale is tiny; production would need retention, deletion, and access-control policy.
