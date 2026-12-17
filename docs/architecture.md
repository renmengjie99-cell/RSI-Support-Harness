# Architecture

SupportLoop separates the reusable agent harness from the customer-service domain layer.

## Layers

```mermaid
flowchart TD
    U[User / Web / MCP / Channel] --> I[Interfaces: FastAPI, SSE, Streamlit, ChannelAdapter]
    I --> S[CustomerServiceSession]
    S --> R[SupportLoop runtime: FSM, policy, confirmation, handoff, audit, trace]
    R --> H[CoreCoder harness: Agent loop, tools, context, permissions]
    R --> T[Domain tools: query_product, query_order, search_kb, escalate]
    T --> D[(Mock product/order data + policy KB)]
    R --> M[(Memory store)]
    R --> G[Guard registry / evolution / skills]
    H --> DOC[Document domain pack]
```

## Request lifecycle

1. An interface (FastAPI `/chat`, SSE `/chat/stream`, MCP, CLI, or `MockChannel`) receives a customer message.
2. `CustomerServiceSession` obtains the per-session lock and checks `message_id` idempotency.
3. The session loads customer-scoped memory and builds a structured prompt with tool descriptions and active guards.
4. `CustomerAgent` runs the CoreCoder tool loop with stop conditions: max steps, max tool calls, repeated calls, and token budget.
5. Every tool passes through permission checks, optional confirmation, the sandbox policy, the timed executor, and audit logging.
6. The reply is validated for citations, escalation, and handoff; a `HandoffPacket` is created when needed.
7. Trace, audit, usage, latency, and FSM state transitions are recorded.

## Main modules

| Path | Role |
|---|---|
| `corecoder/` | Upstream fork: loop, tool base, context compaction, permissions, session, CLI. |
| `supportloop/runtime/` | `service.py`, `fsm.py`, `confirmation.py`, `policy.py`, `handoff.py`, `audit.py`, `trace.py`, `sandbox.py`, `session_guard.py`. |
| `supportloop/tools/` | Four customer-service tools and the read-only/write executor. |
| `supportloop/memory/` | Fact extraction and SQLite memory store with provenance and customer isolation. |
| `supportloop/rag/` | Embedding adapters and a local SQLite vector store. |
| `supportloop/guards/` | YAML guard registry, active/history/candidate sets, shadow statistics. |
| `supportloop/evolve/` | Guard evolution helpers and the RSI-lite meta-skill workspace. |
| `supportloop/domain/doc/` | Document domain pack: upload, parse, retrieval, summary, citations. |
| `supportloop/interfaces/` | FastAPI/SSE, channel contract, Streamlit demo, CLI. |
| `mcp/` | MCP stdio server plus HTTP gateway/server with auth and confirmation. |
| `web/` | Production frontend workspace; backend wrapper now, React UI pending. |

## Design principles

- **Evidence first**: price, stock, order status, policy, and timing must come from tools or knowledge retrieval.
- **Default deny**: unregistered tools, unauthorized paths, and unconfirmed writes are rejected.
- **Structured state**: conversation state, tool calls, citations, confirmations, and handoff live in typed state, not only in prose.
- **Separate evaluation layers**: internal business benchmark, G13 behavior checks, public benchmarks, and engineering measurements are reported separately.
- **Human handoff, not multi-agent theater**: escalation creates a structured HandoffPacket; multi-agent was piloted and rolled back after a negative result.
