# Diagnosis: failure clusters on τ² retail native results

Input is a `tau2_native_results*.json` produced by `scripts/run_tau2_native.py`.
Each detail row has: `id`, `reward`, `error`, `db_match`, `action_checks`,
`actions_matched`, `actions_total`, `nl_assertions`, `nl_met`, `guard_used`.

## Failure classes

- `missing_write_action` — a write tool expected in the reference action list
  was not called (`action_checks[].matched == false` for a write tool such as
  `return_delivered_order_items`, `exchange_delivered_order_items`,
  `modify_pending_order_items`, `modify_pending_order_address`,
  `modify_user_address`, `cancel_pending_order`).
- `db_mismatch_after_actions` — expected read/write actions were attempted but
  the final DB state still differs (`db_match == false`).
- `nl_assertion_failed` — DB matched but at least one NL assertion failed.
- `error` — runtime/API error: external, do not mine.
- `other` — unclassified: do not mine.

## Mining rules

- Count support by unique task id within the q's Tq.
- `min_support = 2`; singleton clusters are diagnostic only.
- For `missing_write_action`, collect the union of missing write tool names
  across the failing tasks for this q (e.g. `modify_pending_order_address`,
  `modify_user_address`) and report the task ids in `failure_ids`.
- Do not use Q_heldout failures to propose or tune guards.
