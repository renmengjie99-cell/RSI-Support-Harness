# web/frontend

React/Vite production frontend placeholder.

Status: **not implemented yet**. The current demo UI is Streamlit
(`supportloop/interfaces/web.py`). A standalone UI handoff package was
prepared separately; see `docs/post-final/frontend.md`.

When building the production UI, keep the API contract in
`supportloop/interfaces/api.py` unchanged: `/chat` returns reply, citations,
confirmation state, and HandoffPacket; `/chat/stream` emits SSE `token`,
`meta`, `error`, and `[DONE]` events.
