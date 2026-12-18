# web/backend

## Local workspace

Run `python -m uvicorn web.backend.workspace:app --host 127.0.0.1 --port 8197`
from the repository root after [building the React UI](../README.md).
The local adapter serves the UI and adds workspace endpoints under `/api`.
It uses RSI Closed-Loop Support Harness tools and a real model client. Policy-triggered handoffs
and model-requested handoffs both require confirmation before ticket creation.
Run a single worker to keep conversations in the same in-memory registry.

## Original API

This wrapper exposes the existing FastAPI app at `web.backend.main:app`.

```bash
uvicorn web.backend.main:app --host 127.0.0.1 --port 8000
```

Current endpoints come from `rsi_support_harness/interfaces/api.py`:
- `POST /chat`
- `POST /chat/stream` (SSE)

Authentication, multi-tenant middleware, and route split are planned for the
production frontend milestone and are intentionally not faked here.
