# Part 1: All-Skills 3-Run Confirmation

## Question

Is the all-skills single-agent result stable across runs, and what does it cost?

## Setup

- Task pool: τ² native airline + telecom train, 99 tasks.
- Arms: baseline vs all-skills (single agent).
- Three runs per arm; temperature 0; same code and prompts.
- Metrics: task success and prompt-token usage.

## Results

| Arm | Run 1 | Run 2 | Run 3 | Mean | Mean rate |
|---|---:|---:|---:|---:|---:|
| baseline | 68 | 78 | 70 | 72.0 | 72.73% |
| all-skills | 82 | 75 | 74 | 77.0 | 77.78% |

- Per-run diffs (all-skills − baseline): `[+14, -3, +4]`.
- Mean diff: **+5.0 tasks**.
- Prompt tokens per task: baseline 213,204 → all-skills 245,596 (**+15.19%**).
- Prompt tokens per success: +14.03%.
- Errors: 0 in both arms.

## Gate outcome

- Mean gain ≥ +5 tasks: pass (exactly +5.0).
- Directional runs: 2 of 3 non-negative/positive direction; pass per pre-registered rule.
- Domain non-inferiority: pass; errors zero: pass.
- **Verdict**: borderline boundary pass.

## Interpretation

All-skills improved mean task success by 5 tasks, but the gain is noisy (one run regressed by 3) and costs ~15% more prompt tokens. It is not strong enough to justify keeping a multi-agent architecture by itself.

## Artifact

`evals/results/post_final/multi_agent/part1_all_skills_summary.json`
