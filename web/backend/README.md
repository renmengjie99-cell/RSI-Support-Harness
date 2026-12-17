# web/backend

This wrapper exposes the existing FastAPI app at `web.backend.main:app`.

```bash
uvicorn web.backend.main:app --host 127.0.0.1 --port 8000
```

Current endpoints come from `supportloop/interfaces/api.py`:
- `POST /chat`
- `POST /chat/stream` (SSE)

Authentication, multi-tenant middleware, and route split are planned for the
production frontend milestone and are intentionally not faked here.
