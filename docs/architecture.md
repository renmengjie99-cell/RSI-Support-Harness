# Architecture

RSI Closed-Loop Support Harness separates the reusable agent harness from the customer-service domain layer.

For the whole-system layered architecture, evaluation stack, and controlled self-evolution loop, see [Agent system architecture](agent-system-architecture.md).

## Global architecture

![RSI Closed-Loop Support Harness global architecture: frontend workspace, backend main Agent runtime, model / memory / RAG / evolution, and an eight-step frontend-backend interaction timeline](assets/global-architecture.png)

> High-resolution: [PNG](assets/global-architecture.png) · [Editable SVG](assets/global-architecture.svg) (2560×1600). The bottom row is an eight-step capability-level view of the frontend-backend interaction: session initialization, SSE event subscription, message submission and context assembly, main Agent reasoning and tool decisions, tool execution and RAG retrieval, the confirmation gate and FSM, human handoff and operator takeover, and result archival with the offline evolution loop. For the complete English walkthrough, see [Global architecture explained](global-architecture.md).

## Layers

![RSI Closed-Loop Support Harness sessions, clients, model, storage and customer service tools](assets/architecture.svg)

The [React workspace](../web/README.md) uses the FastAPI adapter in `web/backend/workspace.py`.
It streams turns through `/api/chat/stream` and submits confirmations through `/api/chat`.
The standalone API exposes `/chat` and `/chat/stream` separately.

## Request lifecycle

1. An interface such as the React workspace, standalone API, MCP or CLI receives a customer message.
2. `CustomerServiceSession` obtains the per-session lock and checks `message_id` idempotency.
3. The session builds a prompt with tool descriptions and active guards. Cross-session memory is optional and disabled in the local workspace.
4. `CustomerAgent` runs the CoreCoder tool loop with stop conditions: max steps, max tool calls, repeated calls, and token budget.
5. Every tool passes through permission checks, optional confirmation, the sandbox policy, the timed executor, and audit logging.
6. The workspace checks citations against the current retrieval results. Both agent and policy requests for handoff wait for confirmation before a ticket and `HandoffPacket` are created.
7. Trace, audit, usage, latency, and FSM state transitions are recorded.

## Main modules

| Path | Role |
|---|---|
| `corecoder/` | Upstream fork: loop, tool base, context compaction, permissions, session, CLI. |
| `rsi_support_harness/runtime/` | `service.py`, `fsm.py`, `confirmation.py`, `policy.py`, `handoff.py`, `audit.py`, `trace.py`, `sandbox.py`, `session_guard.py`. |
| `rsi_support_harness/tools/` | Four customer-service tools and the read-only/write executor. |
| `rsi_support_harness/memory/` | Fact extraction and SQLite memory store with provenance and customer isolation. |
| `rsi_support_harness/rag/` | Embedding adapters and a local SQLite vector store. |
| `rsi_support_harness/guards/` | YAML guard registry, active/history/candidate sets, shadow statistics. |
| `rsi_support_harness/evolve/` | Guard evolution helpers and the RSI-lite meta-skill workspace. |
| `rsi_support_harness/domain/doc/` | Document domain pack: upload, parse, retrieval, summary, citations. |
| `rsi_support_harness/interfaces/` | FastAPI/SSE, channel contract, Streamlit demo, CLI. |
| `mcp/` | MCP stdio server plus HTTP gateway/server with auth and confirmation. |
| [`web/`](../web/README.md) | React workspace, assistant-ui message thread, FastAPI adapter and SSE endpoints. |

## Design principles

- **Evidence first**: price, stock, order status, policy, and timing must come from tools or knowledge retrieval.
- **Default deny**: unregistered tools, unauthorized paths, and unconfirmed writes are rejected.
- **Structured state**: conversation state, tool calls, citations, confirmations, and handoff live in typed state, not only in prose.
- **Separate evaluation layers**: internal business benchmark, G13 behavior checks, public benchmarks, and engineering measurements are reported separately.
- **Human handoff, not multi-agent theater**: escalation creates a structured HandoffPacket; multi-agent was piloted and rolled back after a negative result.
