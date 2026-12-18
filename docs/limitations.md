# Limitations

1. **Synthetic business data**: mock products, orders, and policies are not real customer data.
2. **Small internal sets**: 40 dev + 20 held-out scenarios show engineering behavior, not production coverage.
3. **Public benchmark caveats**: several suites are subsets or smoke checks, not official leaderboard submissions.
4. **Self-evaluation risk**: τ² native and some judges use the same model family as the agent; judge settings are not official.
5. **DuReader test**: local test labels are unavailable; reported DuReader results are dev-only.
6. **Model access**: the [workspace](../web/README.md) needs an OpenAI-compatible model service. The downloadable browser demo uses simulated replies.
7. **Local workspace**: the React UI is for one operator using test data. Login and multi-tenant isolation remain open. Keep the service on loopback.
8. **Multi-agent**: piloted and rolled back after negative results; no multi-agent path is active in the main package.
9. **RSI-lite scope**: meta-skill edits only instructions/references/budget in a held-out frozen protocol; it is not full RSI/Skill∞ and did not exceed the baseline.
10. **Not production-hardened**: no high-availability, no full observability stack, no container-grade sandbox.
