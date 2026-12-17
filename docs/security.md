# Security and Governance

## Permission and confirmation

- Tools declare permission levels and metadata: `side_effect`, `read_only`, `timeout_s`.
- Read-only tools may run concurrently; write tools run serially and in input order.
- Write tools require explicit confirmation when enabled.
- Pending confirmations persist in SQLite with TTL, confirmation IDs, duplicate protection, and cross-session isolation.
- `escalate` remains subject to permission, confirmation, and audit in every interface, including MCP HTTP.

## Audit and trace

- `AuditLogger` records tool name, arguments, permission decision, confirmation outcome, and result status.
- Trace records run ID, tool calls, citations, FSM state transitions, usage, and latency.
- Audit can be disabled only for isolated tests via environment variables.

## Sandbox

- Path jail: commands may not escape the configured root.
- Network deny: outbound shell commands are rejected by default.
- Timeout and output caps are enforced by the tool executor.
- This is a structured policy layer, not a kernel/container sandbox.

## Session and idempotency

- Per-session lock prevents interleaved mutation.
- `message_id` idempotency prevents duplicate processing after retries.
- Memory rows carry customer IDs and provenance; cross-customer access is rejected.

## MCP HTTP

- `Authorization: Bearer <MCP_HTTP_TOKEN>` is required; the server fails closed when the token is absent.
- `/mcp` supports initialize, ping, tools/list, and tools/call.
- `/confirm` and `/cancel` execute or cancel pending write actions.
- Health check is read-only and reports service status.

## Known gaps

- No login/multi-tenant production frontend yet.
- Sandbox is not container isolation.
- Public LLM endpoints and API keys must stay in `.env`, never in git.
