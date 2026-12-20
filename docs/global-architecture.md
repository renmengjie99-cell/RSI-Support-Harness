# Global Architecture

![RSI Closed-Loop Support Harness global architecture: frontend workspace, backend main Agent runtime, model / memory / RAG / evolution, and an eight-step frontend-backend interaction timeline](assets/global-architecture.png)

> High-resolution: [PNG](assets/global-architecture.png) · [Editable SVG](assets/global-architecture.svg) (2560×1600).

This document explains the global architecture diagram for **RSI Closed-Loop Support Harness**. The diagram is a capability-level view of the system rather than a deployment topology: it shows what each part is responsible for, how the frontend and backend collaborate during a turn, and where memory, retrieval, governance, human handoff, audit, and controlled evolution sit in the loop.

---

## 1. How to read the diagram

The diagram has four parts:

| Part | What it shows |
|---|---|
| **1 · Frontend workspace** | The operator-facing console: inbox, conversation thread, real-time progress, evidence cards, confirmation cards, handoff packet, run record, and customer view. |
| **2 · Backend runtime** | The FastAPI session layer and the controlled **main Agent**: session entry, SSE events, state projection, context assembly, the tool loop, permissions, the confirmation gate, tools, audit, and integration surfaces. |
| **3 · Model, memory, knowledge, and evolution** | The model gateway, short-term context, long-term memory, FSM and confirmation persistence, RAG knowledge bases, rule guards, guard evolution, and the RSI-lite meta-skill loop. |
| **4 · Interaction timeline** | Eight conceptual steps that trace a customer message from the frontend to the backend, through the main Agent and tools, back to the frontend, and into the offline evolution loop. |

The arrows between the columns represent the main exchanges:

- **Frontend ↔ Backend**: the frontend sends messages, confirm / cancel decisions, and operator actions; the backend returns SSE events, evidence cards, confirmation requests, handoff summaries, and final snapshots.
- **Backend ↔ Model / Memory / Knowledge**: the backend sends assembled context and tool results and receives model decisions, retrieved evidence, stored facts, and guard configuration. It persists confirmations, state transitions, audit records, and traces.

---

## 2. Frontend: operator workspace

The frontend is a three-pane support workspace built for an operator who needs to see both the conversation and the evidence behind it.

Its main capabilities are:

- **Session selection and initialization** — pick a customer or session and load the customer profile, order context, conversation summary, and current session state.
- **Message composition** — send free-form text or trigger common intents such as order lookup, policy question, or refund request.
- **Real-time process feedback** — show state hints, tool calls, and streamed answer tokens while a turn is running.
- **Evidence cards** — render structured order cards, policy citations, and the underlying knowledge article.
- **Confirmation and cancellation** — display a pending confirmation card for writes or handoff, with expiry feedback and duplicate-submit protection.
- **Human collaboration** — allow an operator to take over, add internal notes, switch to the customer view, and mark a session as resolved.
- **Session visibility** — expose the operating states: `AI handling`, `awaiting customer confirmation`, `awaiting operator`, `operator handling`, and `resolved`.

The workspace never treats the model's prose as the only source of truth. Structured cards, citations, confirmation state, and handoff data are rendered separately so the operator can verify what happened and why.

---

## 3. Backend: main Agent and controlled runtime

### 3.1 Access and real-time layer

The access layer is responsible for turning a client request into a safe, ordered session turn:

- create or resume a session;
- verify the customer identity and session ownership;
- guard against concurrent turns with a per-session lock;
- reject stale writes using a session version;
- deduplicate messages with idempotency checks;
- stream turn events over SSE: `tool`, `token`, `meta`, `error`, and `done`;
- project the final structured result back to the frontend: text, order card, citations, confirmation state, handoff packet, tool list, usage, latency, and run ID.

### 3.2 Main Agent loop

The backend runs one **main Agent** inside a bounded tool loop. A turn moves through four stages:

1. **Context assembly** — combine fixed instructions (rules, customer, tool descriptions), auxiliary information (long-term memory, summary, current-turn retrieval), and recent conversation.
2. **Reasoning** — let the model decide whether to answer directly or call a tool.
3. **Tool routing and execution** — validate the call, apply permission and confirmation rules, run it with a timeout and sandbox policy, and return the result in order.
4. **Evidence validation and response** — verify citations against the current retrieval result, refuse or escalate when there is no evidence, and produce the final answer or pending action.

The loop has explicit stop conditions: maximum steps, maximum tool calls, repeated-call detection, and a token budget. Errors are returned as structured failures instead of being hidden.

**Grounding support:** when an explicit user intent requires a tool call and the model misses it, the backend can add the missing call. Any added call still passes through the same permission, confirmation, execution, and audit path as a model-initiated call. It is a reliability guard, not a bypass.

### 3.3 Short-term context and compaction

The short-term context uses a three-segment design:

1. **Fixed instructions** — system rules, customer identity, and tool descriptions.
2. **Auxiliary information** — long-term memory, conversation summary, and current-turn retrieval.
3. **Recent conversation** — the most recent dialogue, kept from newest to oldest.

The customer-service context budget is split as: policy **35%**, memory **10%**, summary **15%**, recent dialogue **30%**, and retrieval **10%**.

At the underlying harness level, long contexts are compacted at three thresholds:

- **50%**: trim long tool outputs;
- **70%**: incrementally summarize older dialogue;
- **90%**: hard compaction.

Compaction always preserves tool-call / tool-result pairs. The summary is carried forward and only new content is summarized, rather than rewriting the whole summary each time.

### 3.4 Permissions, confirmation, and policy fallback

Every tool call passes through a governance path:

- **Permission levels** — `READ_ONLY`, `WRITE`, and `DANGEROUS`.
- **Execution order** — read-only tools may run in parallel; write operations run serially.
- **Confirmation gate** — write operations and handoff requests enter `awaiting confirmation` first. No ticket is created before confirmation.
- **Execution boundary** — path sandboxing, network restrictions, per-tool timeouts, and output limits.
- **Policy fallback** — deterministic rules run alongside the model:
  - a generic return-policy question does not automatically bind to a default order;
  - a return exception is raised only when the user gives explicit order context and the order is not returnable;
  - when refund progress is already known from the order query, the model is blocked from escalating only for that reason.

The model may propose an action, but it does not get to override the deterministic escalation policy.

### 3.5 Tool layer

The system exposes four bounded customer-service tools:

| Tool | Purpose | Key controls |
|---|---|---|
| `query_order` | Look up order status, logistics, and refund progress. | Customer-ownership validation; read-only. |
| `query_product` | Look up price, stock, attributes, and product facts. | Real-time facts take precedence over static knowledge. |
| `search_kb` | Retrieve policy or product knowledge and return citations. | Dual knowledge bases; evidence-only answers; refusal when unsupported. |
| `escalate` | Request human handoff and create a structured handoff packet. | Policy checks, confirmation gate, ticket and handoff IDs, audit. |

### 3.6 Observability and integration

The backend records audit events, structured traces, token usage, cost, latency, FSM transitions, citation checks, and handoff IDs. The system can be reached through REST / SSE APIs, MCP over stdio, authenticated MCP over HTTP (with explicit confirm / cancel endpoints), and the CLI.

---

## 4. Model, memory, knowledge, and controlled evolution

### 4.1 Model service

The model access layer uses an OpenAI-compatible LLM gateway for intent understanding, tool selection, answer generation, and streaming. It can point at a remote or local model service. If the model or a tool request fails, the turn returns an explicit error instead of fabricating a successful result.

### 4.2 Memory and state

The system keeps several kinds of state separate:

- **Short-term context** — the three-segment context described above, including budgeted assembly and three-level compaction.
- **Long-term memory** — a customer-scoped fact store. It records stable facts only, with provenance, confidence, and expiry; it supports deduplication and retraction, isolates records by `customer_id`, and is disabled by default. It deliberately avoids sensitive personal data and volatile information such as price, stock, or live logistics.
- **Conversation FSM** — seven states: `idle`, `thinking`, `tool_running`, `awaiting_confirmation`, `handoff`, `done`, and `stopped`. Illegal transitions are rejected.
- **Pending confirmations** — persisted with a TTL (120 seconds by default), claimed once to prevent replay, scoped by customer and session, guarded against duplicate confirmation, and recoverable after restart.
- **Audit and trace** — per-turn run ID, tool calls, state transitions, citation sources, token usage, cost, and latency. These records support replay, evaluation, and evolution analysis.

### 4.3 Knowledge and evidence: dual RAG

The RAG layer maintains two knowledge bases: **policy knowledge** and **product knowledge**.

- Documents are chunked at roughly 400 characters with 50-character overlap.
- Retrieval combines vector search with a keyword fallback.
- Policy answers carry citations such as `[KB#...]` and `[P#...]`.
- Citations are checked against the current turn's retrieval hits; invalid citations are filtered out.
- When no supporting evidence is retrieved, the system refuses or escalates instead of guessing.
- Prices, stock, and order status are always treated as real-time facts from tools, not as static knowledge-base facts.

The architecture treats retrieval quality, citation correctness, and refusal behavior as separate evaluation concerns.

### 4.4 Guards and controlled evolution

The evolution loop is intentionally narrow and reversible.

**Rule guards** are versioned and run in `off`, `shadow`, or `active` mode. They encode deterministic fixes for recurring failures, such as the escalation policy refinements described above.

**Guard self-evolution** follows a gated pipeline:

`failure taxonomy → recurring-failure mining → candidate guard → shadow run → gate evaluation → activate or roll back`

The gate checks overall success rate, slice-level regressions, handoff completeness, memory leakage / staleness, and over-escalation behavior.

**RSI-lite** evolves only the meta-skill's instructions, references, and budget. It cannot modify scoring, the question bank, the runner, or the gates. The evaluation sets are frozen (`Q_dev` 36 items and `Q_heldout` 31 items), read-only integrity checks protect boundary assets, and held-out evaluation is run once after pre-registration. Negative results are retained and rolled back instead of being hidden. RSI-lite is a controlled, auditable improvement loop, not an unrestricted self-modifying system.

---

## 5. Frontend-backend interaction in eight steps

The bottom row of the diagram summarizes one complete loop from a customer message to an auditable closed-loop outcome.

### Step 1 — Session initialization

**Direction:** frontend → backend

The operator selects a customer or session. The backend creates or resumes the session, verifies customer identity, and loads the customer context, order context, conversation summary, and current state. The frontend keeps the session version so concurrent or stale updates can be rejected.

**Capabilities involved:** session memory, customer context, session lock, version check.

### Step 2 — Real-time event subscription

**Direction:** backend → frontend

The frontend subscribes to the turn's SSE stream. `tool` events show which tool is being called, `token` events stream answer text, `meta` returns the final structured snapshot, `error` reports an explicit failure, and `done` closes the turn. The frontend updates progress and draft content in real time without losing the final snapshot.

**Capabilities involved:** SSE event stream, streaming output, result projection.

### Step 3 — Message submission and context assembly

**Direction:** frontend → backend → main Agent

The frontend submits the message together with session version and any confirm / cancel action. The backend checks the session lock and message idempotency, then assembles the short-term context: fixed instructions + auxiliary information (long-term memory, summary, current-turn retrieval) + recent conversation. The prompt is compacted according to budget and the three compaction thresholds.

**Capabilities involved:** short-term memory, context budget, long-term memory / retrieval, message idempotency.

### Step 4 — Main Agent reasoning and tool decision

**Direction:** main Agent ↔ model

The main Agent decides whether to answer directly or call a tool within the controlled tool loop. For explicit intents, Grounding can add missing order, product, policy, or escalation calls. Every call still goes through the normal governance path. The loop stops at the configured step limit, tool-call limit, repeated-call detection, or token budget.

**Capabilities involved:** main Agent, tool loop, Grounding completion, stop conditions.

### Step 5 — Tool execution and RAG retrieval

**Direction:** main Agent → knowledge / tool layer

Read-only tools may run in parallel; write operations run serially. Each call passes through permission checks, sandbox rules, timeout handling, and audit logging. Orders and products come from real-time tools; policy questions use the dual knowledge bases and return citations. If evidence is missing, the system must refuse or escalate rather than invent an answer.

**Capabilities involved:** permission levels, sandbox / timeout, RAG retrieval, citation validation, refusal.

### Step 6 — Confirmation gate and state machine

**Direction:** backend ↔ frontend

A write operation or handoff first enters `awaiting confirmation`; the frontend displays a confirmation card. Confirm or cancel is sent back to the backend, which verifies the confirmation ID, TTL, and duplicate-submission state. The FSM allows only legal state transitions, confirmation records are persisted, and a pending confirmation can be recovered after restart.

**Capabilities involved:** confirmation gate, persisted confirmation, FSM, idempotency / replay protection.

### Step 7 — Human handoff and operator takeover

**Direction:** backend → frontend → operator

After confirmation, the backend creates a structured `HandoffPacket` containing the goal, entities, findings, promises, citations, todos, recommended action, and ticket / handoff identifiers. The frontend moves the session from `awaiting operator` to `operator handling`. The operator can take over, add internal notes, and switch to the customer view.

**Capabilities involved:** human handoff, handoff packet, operator workspace, customer view.

### Step 8 — Result archival and evolution loop

**Direction:** backend → frontend · offline loop

The final result, order card, citations, and state are returned to the frontend over SSE. At the same time, the backend records audit, trace, usage, latency, state transitions, and optional long-term memory. Offline, the system uses failure taxonomy, shadow runs, gates, and frozen held-out sets to drive guard evolution and RSI-lite. Any change that fails its gate is rolled back.

**Capabilities involved:** audit / trace, optional long-term memory, guard evolution, RSI-lite, gates and rollback.

---

## 6. Design principles and scope

- **Evidence first** — order status, product facts, policy answers, and timing must come from tools or retrieval, not unsupported model prose.
- **Default deny** — unregistered tools, unauthorized paths, and unconfirmed writes are rejected.
- **Structured state** — conversation state, tool calls, citations, confirmations, and handoff are represented as structured state, not only as chat text.
- **Human handoff, not multi-agent theater** — the production path uses one main Agent plus a structured handoff packet. Multi-agent designs were evaluated and rolled back after a negative result.
- **Controlled evolution** — changes go through shadow runs, gates, and frozen held-out evaluation; failures are rolled back and negative results are kept.
- **Separate evaluation layers** — internal business tasks, behavior and safety checks, public benchmarks, and engineering load tests are reported separately; they are not collapsed into a single composite score.

**Scope note:** the diagram describes the capability architecture. It intentionally uses conceptual names such as *main Agent*, *short-term memory*, *confirmation gate*, and *handoff packet* instead of implementation file names. Business data is synthetic, the public demo is isolated, and the local operator workspace is a single-operator setup rather than a production multi-tenant deployment. See [Architecture](architecture.md) for the concise layer view and module map, and [Evaluation](evaluation.md) for how each capability is measured.
