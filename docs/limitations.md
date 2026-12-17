# Limitations

1. **Synthetic business data**: mock products, orders, and policies are not real customer data.
2. **Small internal sets**: 40 dev + 20 held-out scenarios show engineering behavior, not production coverage.
3. **Public benchmark caveats**: several suites are subsets or smoke checks, not official leaderboard submissions.
4. **Self-evaluation risk**: τ² native and some judges use the same model family as the agent; judge settings are not official.
5. **DuReader test**: local test labels are unavailable; reported DuReader results are dev-only.
6. **ABI / config**: `.env` and external API keys are required for real model runs; offline demo uses deterministic DemoLLM.
7. **Production frontend**: React/Vite UI, login, and multi-tenant isolation are pending; only the API/SSE backend and Streamlit demo exist.
8. **Multi-agent**: piloted and rolled back after negative results; no multi-agent path is active in the main package.
9. **RSI-lite scope**: meta-skill edits only instructions/references/budget in a held-out frozen protocol; it is not full RSI/Skill∞ and did not exceed the baseline.
10. **Not production-hardened**: no high-availability, no full observability stack, no container-grade sandbox.
