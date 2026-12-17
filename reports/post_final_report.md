# Post-final Report

## 1. MCP over HTTP

Completed. `mcp/gateway.py` and `mcp/http_server.py` expose authenticated MCP over HTTP with `/health`, `/mcp`, `/confirm`, `/cancel`; stdio server unchanged. Validation: HTTP checks 35/35, stdio regression 7/7, MCP pytest 92 passed.

## 2. Multi-agent pilot

Negative result; rolled back.

- Part 1: all-skills vs baseline, 3 runs on 99 τ² tasks: mean 77.0 vs 72.0 (+5.0 tasks), prompt tokens +15.19%. Gate borderline pass.
- Part 2: lean specialist on 41 telecom tasks: agent prompt tokens -30.24%, but TSR 35.33 vs 38.67 and non-inferiority failed. Rolled back.

Documents: `docs/post-final/multi-agent/`.

## 3. RSI-lite

Completed Stages A–E. Q_heldout 22/31 → 27/31 (+5), held-out gap -0.3334, G-D PASS → RETAIN_M1. M1 ties M0/baseline on Q_dev (32/36) and does not exceed baseline. Scope is limited to meta-skill instructions/references/budget with read-only scoring and data.

Document: `docs/post-final/rsi-lite.md`.

## 4. Production frontend

Not implemented yet. The API/SSE backend and Streamlit demo are present; `web/backend/main.py` wraps the API. The React/Vite UI, login, multi-tenant isolation, citation/confirm/handoff components, and E2E tests remain next.
