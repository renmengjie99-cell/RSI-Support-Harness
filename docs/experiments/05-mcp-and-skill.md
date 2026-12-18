# MCP, Skills, and Channels

## MCP

- stdio server: `mcp/server.py` exposes the four customer-service tools through `tools/list` and `tools/call`.
- HTTP server: `mcp/http_server.py` + `mcp/gateway.py` add Bearer auth, `/health`, `/mcp`, `/confirm`, `/cancel`.
- Governance is preserved: write tools still require confirmation; audit records the call.

Validation:

- HTTP checkpoint checks 35/35; stdio regression 7/7; MCP pytest 92 passed.

## Skills

- `rsi_support_harness/skills/loader.py` discovers `SKILL.md` packages (refund, warranty, complaint).
- A skill provides additional instructions/context for a class of requests.
- Skill activation is explicit; the base four-tool loop remains unchanged.

## Channel

- `rsi_support_harness/interfaces/channel.py` defines the ChannelAdapter contract and `MockChannel` for local tests.
- `per_session` lock prevents concurrent writes to one session.

## Limits

- MCP HTTP is a local authenticated service, not a public deployment.
- Skill set is small and deterministic; no marketplace or remote skill fetching.
