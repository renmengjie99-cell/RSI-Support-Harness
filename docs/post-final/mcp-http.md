# MCP over HTTP (Post-final)

## Scope

MCP over HTTP exposes the same customer-service tools as the stdio server while preserving permission, confirmation, and audit behavior.

## Endpoints

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/health` | No | Liveness |
| POST | `/mcp` | Bearer | JSON-RPC: initialize, ping, tools/list, tools/call |
| POST | `/confirm` | Bearer | Execute a pending confirmation |
| POST | `/cancel` | Bearer | Cancel a pending confirmation |

`MCP_HTTP_TOKEN` is required; when unset the server refuses to start and requests fail closed.

## Implementation

- `mcp/gateway.py`: tool gateway with per-customer/session confirmation store, audit logger, permission checks, and tool dispatch.
- `mcp/http_server.py`: FastAPI transport + Bearer authentication.
- `mcp/server.py`: unchanged stdio transport.

## Validation

- HTTP checkpoint checks: 35/35.
- Stdio regression: 7/7.
- MCP test suite: 92 passed.

## Limits

- It is an authenticated local/HTTP service, not a public multi-tenant deployment.
- Confirmation storage is SQLite; production would need a shared durable store.
- Escalation still requires confirmation/audit; do not bypass governance for remote calls.
