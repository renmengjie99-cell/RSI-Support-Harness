# Multi-Agent Pilot (Post-final, Negative Result)

## Decision

The multi-agent pilot was rolled back. No multi-agent implementation is present in the main `rsi_support_harness/` package.

## Why

- The first pilot compared a single-agent baseline with an all-skills single agent and a router/skill multi-agent variant. The router variant did not beat all-skills and failed its gate; Supervisor+Specialists was not promoted.
- A later closeout split into two independent Parts:
  - **Part 1**: confirm whether the all-skills single-agent gain was stable across 3 runs and measure cost.
  - **Part 2**: test a narrow lean-specialist variant whose primary goal was cost reduction, without sacrificing task success.

Part 1 produced a borderline positive task gain but increased prompt tokens. Part 2 reduced cost but failed the TSR non-inferiority gate. Both were recorded and rolled back.

## Documents

- [Part 1: all-skills 3-run confirmation](part1-all-skills-confirmation.md)
- [Part 2: lean specialist cost experiment](part2-lean-specialist.md)

## Result summaries

- `evals/results/post_final/multi_agent/part1_all_skills_summary.json`
- `evals/results/post_final/multi_agent/part2_lean_specialist_summary.json`

## Boundary

- The main branch keeps only documentation and summaries.
- Experimental multi-agent code is not part of the release package or CI.
