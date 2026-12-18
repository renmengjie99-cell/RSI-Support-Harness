# Budget policy

Environment variables (defaults in parentheses):

- `META_MAX_ITERS` (3): max meta evolution rounds.
- `META_MAX_CANDIDATES_PER_ROUND` (2): max meta candidates per round.
- `META_MAX_INNER_EVALS_PER_Q` (4): max inner-loop candidate evaluations per q.
- `META_API_CAP_USD` (5.0): total API budget cap.

Rules:

- Check budget before every inner candidate evaluation; stop immediately when
  the cap would be exceeded and record `budget_exhausted`.
- Count tokens/cost for every evaluation in `meta_ledger.jsonl`; prefer
  `summary.usage.cost_total_all` when > 0, otherwise estimate from
  prompt/completion tokens with the configured pricing and record both.
- Every candidate needs `proposal.json`, reviewer decision, gate decision,
  and archive entry before it can be selected.
- Save a snapshot of `meta_skill` at every round; rollback to m0/seed on any
  gate failure.
