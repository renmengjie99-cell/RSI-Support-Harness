# web

Production frontend workspace.

- `backend/`: thin FastAPI entrypoint that serves the SupportLoop API/SSE.
  The current MVP implementation lives in `supportloop/interfaces/api.py`.
- `frontend/`: React/Vite production UI. **Not yet implemented**; the existing
  Streamlit single-page demo is `supportloop/interfaces/web.py`, and the
  standalone frontend handoff package is documented in
  `docs/post-final/frontend.md`.

Production work still to do: login, tenant isolation, citations, confirm
modal, Handoff cards, SSE reconnection, and E2E tests.
