# Production Frontend (Post-final)

## Status

Not yet implemented in the main repository.

Current state:

- FastAPI `/chat` and `/chat/stream` exist in `supportloop/interfaces/api.py` with reply, citations, pending confirmation, handoff, usage, and SSE events.
- Streamlit single-page demo: `supportloop/interfaces/web.py`.
- A standalone frontend handoff package was prepared for a collaborator:
  - requirements and scope,
  - API contract (`/chat`, `/chat/stream`),
  - sample requests/responses and SSE events,
  - result-summary data for a read-only evaluation dashboard,
  - a zero-dependency Python mock server.

## Production work still required

- React/Vite UI in `web/frontend/`.
- Login and multi-tenant isolation enforced at API/service layer, not just UI.
- Citation panel, confirmation modal, Handoff card, session list.
- SSE reconnect and error states.
- E2E tests for three scenarios and cross-tenant isolation checks.

The handoff package did not include `.env`, API keys, raw restricted data, or large logs, and did not modify the original project directory.
