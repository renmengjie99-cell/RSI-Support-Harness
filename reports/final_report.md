# RSI Closed-Loop Support Harness Final Report

## Summary

RSI Closed-Loop Support Harness is a customer-service agent runtime built on the CoreCoder harness. It adds evidence-first RAG, cross-session memory, an explicit conversation FSM, persistent confirmation, human handoff, permissions/audit/sandbox, guard evolution, MCP (stdio + HTTP), Skills, FastAPI/SSE, and a document domain pack.

The project is an engineering and evaluation artifact, not a production system. The main claim is that each capability is implemented, separated, and measured on its own layer without collapsing everything into a single score.

## Main results

### Internal business benchmark

- B4 dev 39/40 (97.5%); held-out 19/20 (95.0%).
- B5-new dev 40/40; guard-val 18/18; final-heldout 19/20.
- Held-out repeated 3 times: 20/20 ×3.
- RAG recall@3 100% dev and held-out; memory 10/10; document pack 10/10.
- Citation audit 37/37; refusal audit 15/15.

### G13 behavior

- Strict FSM 15/15.
- Confirmation persistence/timeout/duplicate/cross-session 24/24.
- Safety matrix 7/7.

### Public layer

- Intent full 86.10% (public-test 85.41%).
- Regulations recall@3 97.5%, top1 95.0%, abstention 100% (×3 identical).
- SafetyBench full 89.02%.
- τ² native retail 88.39%; BFCL minimal 88.44%.
- DuReader QLoRA v2 dev 40.63 / 36.76.
- Locust P95 1,400 ms at 20 concurrent users.

### Post-final

- MCP over HTTP implemented and validated; stdio server preserved.
- Multi-agent piloted and rolled back: Part 1 all-skills +5.0 mean tasks at +15.19% prompt tokens; Part 2 cost -30.24% but TSR non-inferiority failed.
- RSI-lite completed Stages A–E; M1 tied Q_dev (32/36) and improved Q_heldout seed 22/31 → 27/31; held-out gap -0.3334; RETAIN_M1, ties baseline.
- Production frontend is the main remaining milestone; Streamlit demo and handoff package exist.

## Key engineering decisions

1. Single agent + tools + governance instead of multi-agent orchestration; multi-agent produced no positive result.
2. Explicit FSM and persistent confirmation instead of trusting prompt-only state.
3. Separate internal, behavior, public, and engineering scorecards.
4. Guard updates are gated and auditable; held-out data is protected.
5. RSI-lite keeps meta-editing narrowly scoped and hash-checked.

## Limitations

See `docs/limitations.md`. Key ones: synthetic internal data, small held-out sets, non-official public subsets, model self-evaluation risk, and pending production frontend.
