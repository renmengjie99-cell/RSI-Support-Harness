# Guard Evolution

## Question

Can failure-driven guard updates improve behavior safely without touching held-out data or breaking older cases?

## Pipeline

1. `taxonomy.py`: classify failures.
2. `mine.py`: select actionable failure clusters.
3. `propose.py`: generate candidate guard YAML.
4. Shadow/active evaluation and regression gate.
5. `gate.py` / ledger: accept or reject candidate.
6. Active guard set is versioned; history kept.

## Results

| Item | Result |
|---|---:|
| B5-new dev | 40/40 |
| B5-new guard-val | 18/18 |
| B5-new final-heldout | 19/20 |
| Internal held-out ×3 | 20/20 ×3 |
| FSM / confirmation / safety matrix | 15/15 / 24/24 / 7/7 |

## Findings

- Guard evolution is useful when failures are recurring and classifiable, but it cannot fix missing capabilities.
- Held-out protection and regression gates are essential; otherwise guards overfit the dev set.
- A guard that helps one scenario can regress another; candidate selection needs explicit gate reasons and audit records.

## Limits

- Guard YAML is prompt-level behavior control, not code self-modification.
- Small evaluation sets; no real production traffic.
