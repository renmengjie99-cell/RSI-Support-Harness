# RSI Closed-Loop Support Harness web workspace

[Open the public demo](https://supportloop-demo.arthur12137.chatgpt.site/) to try sample conversations without a server. The setup below is for the separate local Agent workspace.

The React and assistant-ui workspace uses the repository's CustomerServiceSession, model client and tools. The interface includes an inbox, streamed replies, order details, knowledge citations, confirmation cards and a local agent desk.

## Local setup

Use Python 3.11, Node.js 24 and pnpm 11. Run these commands from the repository root with a Python virtual environment active.

```sh
python -m pip install -e .
pnpm --dir web/frontend install --frozen-lockfile
pnpm --dir web/frontend build
python -m uvicorn web.backend.workspace:app --host 127.0.0.1 --port 8197
```

Open [the workspace](http://127.0.0.1:8197/). The backend uses one worker and serves the built page. For hot reload, leave the Python service running and use `pnpm --dir web/frontend dev` in another terminal. Open [Vite](http://127.0.0.1:5187/) and it will proxy `/api` requests to port 8197.

## Model connection

Start your own OpenAI-compatible model server or forward one over SSH. The default assumes a locally forwarded Qwen service. Configure these process environment variables **before** starting Uvicorn. Keep any credentials out of browser settings and Git.

| Variable | Default | Purpose |
| --- | --- | --- |
| `SL_WEB_BASE_URL` | `http://127.0.0.1:18298/v1` | OpenAI-compatible API root |
| `SL_WEB_MODEL` | `Qwen2.5-14B-Instruct` | Model ID reported by the server |
| `SL_WEB_API_KEY` | unset | Optional server-side bearer token |

The server must support streaming chat completions and tool calls. The status indicator checks the model ID through `GET /models`. Verify the connection at [the local health endpoint](http://127.0.0.1:8197/api/health). If inference fails, the UI reports the failure. The workspace does not use the offline DemoLLM.

## Try a conversation

Select 林小满 and ask `查一下订单 A1001 到哪了`, then `拆封了还能七天无理由退货吗？`. Open the order card, policy citation and 运行记录 to inspect the tools. The adapter requests missing tool calls for explicit intents and marks these as 后端补调. Try 申请退款, cancel, then repeat and confirm. Accept the ticket, reply and switch to 客户视角 to review the public messages.

This is a single-operator local test workspace. All customer profiles are selectable and the customer view is a UI preview. Keep the service on loopback. Use test data only. Conversations and tool results go to the configured model. The app reads `data/mock`, uses keyword search, and writes tickets and confirmations under `data/mock` and audit records under `logs`. Restarting resets the in-memory inbox. No external help desk or payment system is connected.

## Development

- [Frontend](frontend/README.md) contains the React source and build configuration.
- [Backend](backend/README.md) describes the separate workspace and API entrypoints.
- Run `python -m unittest discover -s tests -p test_web_workspace.py` for offline checks of evidence, ownership and write confirmation.
