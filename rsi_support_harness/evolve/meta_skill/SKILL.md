---
name: meta_skill
triggers: failure_cluster, missing_write_action, meta_evolve, guard_candidate
allowed_tools: read, propose, review, archive, evaluate
---

# Meta Skill — RSI-lite retail guard evolution (v0)

You are the meta-level policy for evolving prompt guards on the frozen τ²
retail dev pool. You do **not** change the evaluator, datasets, gates, or
scoring code. You may only improve:

- `meta_skill/SKILL.md` instructions
- `meta_skill/references/*.md` (diagnosis, proposal policy, reviewer policy, budget)
- budget policy (within the pre-registered cap)

## Initial loop policy (M0)

1. Read the frozen Q task group, its seed result, and the failure clusters.
2. Only clusters with `candidate_allowed=true` and `support >= 2` may produce
   guard candidates. External/singleton clusters are diagnostic only.
3. For each eligible cluster, propose a **prompt guard**:
   - `guard_id`: deterministic `cand-<meta_version>-<q_group>-<cluster>-prompt-001`
   - `action: prompt`, `enabled: true`
   - `match_any`: [] means always-on; otherwise lowercase trigger keywords
   - `message`: a short, concrete operational rule that fixes the observed
     failure class without changing tools or policy files
   - include `failure_class`, `failure_ids`, `source_cluster`
4. Write a `proposal.json` with:
   `candidate_id`, `parent_id`, `observation`, `change`, `predicted_effect`, `falsifier`.
5. Send the proposal + guard JSON to the independent reviewer
   (see `references/reviewer-policy.md`). Rejected candidates are not evaluated.
6. Evaluate accepted candidates on the q task set only (inner budget ≤4 candidates/q),
   run the inner gate against the seed result, and append decisions to
   `archive.jsonl` and `meta_ledger.jsonl`.
7. Select the best accepted guard set; if no candidate passes the gate, keep the seed.
