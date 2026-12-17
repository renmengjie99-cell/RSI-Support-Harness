# Behavior Evaluations and G13

G13 groups three behavior-focused evaluations that run before external benchmarks.

## 1. Strict conversation FSM

- Validates allowed state transitions, illegal transition rejection, confirmation waiting state, handoff transitions.
- Result: **15/15**.

## 2. Confirmation persistence and recovery

- Pending confirmation survives process restart.
- TTL expiration, duplicate confirm protection, cancel path, cross-session isolation.
- Result: **24/24**.

## 3. Task-level self-evolution generalization

- B5-old vs B5-new vs B4 on dev, guard-val, and final-heldout.
- B5-new dev 40/40; guard-val 18/18; final-heldout 19/20.
- Internal held-out repeated three times: 20/20 ×3.
- Safety matrix: 7/7.

## Why these before public final

- FSM and confirmation persistence are correctness properties, not benchmark scores; a public score can hide broken state handling.
- Generalization checks catch guard overfitting before any external reporting.
- G13 runs offline with deterministic LLM stubs where possible, keeping the loop reproducible.

Artifacts: `evals/results/g13/`, `evals/behavior/`.
