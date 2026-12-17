# Part 2: Lean Specialist Cost Experiment

## Question

Can a narrow two-route lean specialist reduce cost by at least 20% on a telecom subset while keeping task success non-inferior to all-skills?

## Setup

- Subset: 41 telecom tasks (two issue categories).
- Control: all-skills single agent.
- Treatment: lean specialist with trimmed policy and route-specific prompting.
- Three runs; primary metric is agent prompt tokens per task; non-inferiority gate on TSR.

## Results

| Arm | Run 1 | Run 2 | Run 3 | Mean |
|---|---:|---:|---:|---:|
| all-skills | 41/41 | 37/41 | 38/41 | 38.667 |
| lean-specialist | 34/41 | 37/41 | 35/41 | 35.333 |

Cost:

- Agent prompt tokens per task: 146,893 → 102,474 (**-30.24%**).
- Total prompt tokens: 224,160 → 175,715 (-21.61%).
- Errors: 0; fallback 0; router errors 0.

## Gate outcome

- Cost reduction ≥ 20%: pass (-30.24%).
- TSR non-inferiority (lean ≥ all-skills − 1): **fail** (35.33 vs 38.67, gap -3.33).
- **Verdict**: fail overall; rolled back.

## Interpretation

The lean variant cut prompt cost substantially, but the task-success drop exceeded the pre-registered tolerance. A cost-only win is not enough for a customer-service agent; the architecture remained single-agent.

## Artifact

`evals/results/post_final/multi_agent/part2_lean_specialist_summary.json`
