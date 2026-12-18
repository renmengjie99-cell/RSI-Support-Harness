# Production Frontend (Post-final)

## Status

The [local React workspace](../../web/README.md) now includes a session list, order cards, citations, confirmation prompts and handoff summaries. Its FastAPI adapter streams model responses and records tool use.

Current state:

- FastAPI `/chat` and `/chat/stream` exist in `rsi_support_harness/interfaces/api.py` with reply, citations, pending confirmation, handoff, usage, and SSE events.
- Streamlit single-page demo: `rsi_support_harness/interfaces/web.py`.
- A standalone frontend handoff package was prepared for a collaborator:
  - requirements and scope,
  - API contract (`/chat`, `/chat/stream`),
  - sample requests/responses and SSE events,
  - result-summary data for a read-only evaluation dashboard,
  - a zero-dependency Python mock server.

## Production work still required

- Login and multi-tenant isolation enforced at API/service layer, not just UI.
- SSE reconnection and recovery of interrupted conversations.
- E2E tests for three scenarios and cross-tenant isolation checks.

The handoff package did not include `.env`, API keys, raw restricted data, or large logs, and did not modify the original project directory.
