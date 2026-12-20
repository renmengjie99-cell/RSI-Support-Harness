# Agent System Architecture

![RSI Closed-Loop Support Harness whole Agent system architecture: online runtime stack, evaluation and controlled evolution loop, and an eight-step closed-loop architecture flow](assets/agent-system-architecture.png)

> High-resolution: [PNG](assets/agent-system-architecture.png) · [Editable SVG](assets/agent-system-architecture.svg) (2560×1720).

This document explains the **whole-system architecture** of RSI Closed-Loop Support Harness. It complements the [Global architecture](global-architecture.md) walkthrough: the global diagram emphasizes the frontend, backend, and their eight-step turn interaction, while this diagram emphasizes how the complete Agent system is layered and how the **online runtime, governance, evaluation, and controlled self-evolution** form one closed loop.

The design thesis can be summarized as:

> **Single main Agent + typed tools + short-term and long-term memory + dual-knowledge-base RAG + explicit state machine + confirmation before writes + human handoff + full auditability + layered evaluation + controlled evolution.**

---

## 1. How to read the diagram

The diagram has three main regions:

| Region | Contents |
|---|---|
| **1 · Online runtime stack** (left) | Interface and product layer → session orchestration layer → main Agent tool loop → capability and governance layers → model and data foundation. |
| **2 · Evaluation and controlled evolution** (right) | Four-layer evaluation system, guard-rule evolution, RSI-lite meta-skill evolution, and the frozen boundary that controls what may change. |
| **3 · Closed-loop architecture flow** (bottom) | Eight steps connecting an online request, tool execution, evidence, human handoff, audit, layered evaluation, and gated evolution back into the runtime. |

The two cross-panel arrows carry the closed loop:

- **Record** (online runtime → evaluation): traces, audit records, usage, latency, state transitions, and citation outcomes become evaluation evidence.
- **Write back** (evolution → runtime): a candidate that passes its gate can become an active guard or updated meta-skill configuration; a candidate that fails is rolled back and archived.

---

## 2. Part 1 — Online runtime stack

### 2.1 Interface and product layer

All entry points share the same runtime and governance rules. Changing the entry point cannot bypass permissions, confirmation, sandboxing, or audit.

| Entry point | Role |
|---|---|
| **React support workspace** | Operator console with inbox, conversation thread, order cards, citations, confirmation cards, operator takeover, run history, and customer view. |
| **FastAPI + SSE** | One-turn REST requests, Server-Sent Events streaming, and health checks. |
| **Streamlit demo** | Single-page demo that calls the same backend. |
| **MCP (stdio / HTTP)** | Tool discovery and calls; HTTP mode supports Bearer authentication and explicit confirm / cancel. |
| **CLI / Channel** | Local scripts, command-line debugging, MockChannel, and future channel adapters. |

### 2.2 Session orchestration layer

The orchestration layer is the total scheduler for one customer-service conversation. It is organized into four capability groups:

- **Access validation and runtime guards**
  - validate customer, session, and session version;
  - per-session lock so requests in the same session run serially;
  - message idempotency so duplicate messages are not executed twice;
  - cross-customer and cross-session isolation.
- **Context and configuration assembly**
  - assemble the three-segment short-term context: fixed instructions + auxiliary information + recent dialogue;
  - apply the context budget: fixed instructions **35%**, long-term memory **10%**, summary **15%**, recent dialogue **30%**, current-turn retrieval **10%**;
  - read only the current customer's long-term memory and filter expired facts;
  - inject active guards and Skills. Skills shape answer strategy only; they do not bypass permissions, confirmation, or audit.
- **Flow and policy control**
  - invoke the main Agent tool loop;
  - enforce the seven-state conversation FSM; illegal transitions raise an error;
  - stop write operations at the confirmation gate — nothing is executed and no ticket is created before confirmation;
  - apply deterministic escalation rules so the system escalates when it should and avoids over-escalation (for example, generic policy questions do not bind to a default order, and known refund progress does not justify escalation);
  - policy veto runs before a model-proposed escalation.
- **Result, handoff, and write-back**
  - validate citations and refuse or escalate when there is no evidence;
  - build a structured `HandoffPacket`: goal, entities, findings, promises, citations, todos, recommended action, escalation reason, ticket ID, and handoff ID;
  - create the ticket only after confirmation and move the session to awaiting operator;
  - optionally write durable facts back to long-term memory;
  - record trace, audit, usage, latency, and state transitions.

### 2.3 Main Agent tool loop

The main Agent combines the reusable CoreCoder base with customer-service extensions.

The loop is:

`user message → model decision (answer or call tool) → governed tool call → result written back → model decides again → final answer / pause`

The loop is bounded by explicit stop conditions:

- maximum number of steps;
- maximum number of tool calls;
- repeated-call detection;
- token budget.

Supporting mechanisms include:

- **Context compaction** — at 50% trim long tool outputs; at 70% incrementally summarize older dialogue; at 90% hard-compact. Tool calls and their results are always kept in pairs.
- **Tool protocol** — every tool has a name, typed parameter schema, permission level, read/write classification, side-effect metadata, and timeout.
- **Grounding completion** — when an explicit user intent requires a tool and the model misses the call, the backend can add the missing call. Added calls still use the same permission, confirmation, sandbox, and audit path.
- **CoreCoder base surface** — model client, tool loop, context handling, permissions, session support, and CLI.

### 2.4 Customer-service capability layer × governance and security layer

Capability execution and the governance gate take effect together: a tool is not just "available"; it is allowed only when both the capability and the governance rules permit it.

**Customer-service capability layer**

- **Four bounded tools**
  - `query_product` — price, stock, attributes;
  - `query_order` — order, logistics, return eligibility, with customer-ownership validation;
  - `search_kb` — policy knowledge retrieval and citations;
  - `escalate` — human escalation and ticket creation.
- **Dual RAG knowledge bases** — policy KB + product KB; ~400-character chunks with 50-character overlap; vector retrieval with keyword fallback; citations such as `[KB#...]`; refusal when no evidence is retrieved.
- **Long-term memory** — stable facts only (preferences, identity, unresolved issues, commitments, order state with expiry); provenance, confidence, and expiry on each fact; isolation by `customer_id`; deduplication and retraction; disabled by default; does not store sensitive personal data or volatile price/stock/logistics data.
- **Skills and document QA** — Skills for refund, warranty, and complaint scenarios; document QA supports upload, parsing, chunking, retrieval, summary, export, and `DOC#` citations (10/10 on the document pack).
- **Cache** — semantic cache and read-only tool-result cache; cache keys include customer ID and knowledge version; write operations, confirmations, and escalations do not use the cache.

**Governance and security layer**

- **Permissions** — `READ_ONLY`, `WRITE`, and `DANGEROUS`; unregistered tools are denied by default.
- **Write confirmation** — persisted confirmation records with TTL, replay protection, and recovery after restart.
- **Execution boundary** — sandbox path jail, network-command denial by default, timeout, and output-length cap. This is a pre-execution policy boundary, not a kernel-level container sandbox.
- **Isolation** — per-session lock, message idempotency, cross-customer and cross-session rejection.
- **Observability** — audit logging, structured trace, state transitions, citation audit, latency, token usage, and handoff IDs.

### 2.5 Model and data foundation

- **LLM service** — OpenAI-compatible model gateway with streaming and tool calling; remote or local model service can be substituted.
- **Business data (synthetic)** — orders, logistics, refund state, product price, stock, and attributes.
- **Vector knowledge base** — SQLite + NumPy vector store; chunking and embedding/knowledge metadata; keyword fallback for offline mode.
- **State storage** — long-term memory store (optional), persisted confirmation records with TTL and recovery, session and summary state.
- **Audit and observability storage** — audit records, structured traces, token/cost/latency, tickets, and handoff IDs.

---

## 3. Part 2 — Evaluation and controlled evolution loop

Evaluation is not only a report card. It is the **examiner** that decides whether a proposed change is allowed to enter the runtime.

### 3.1 Four-layer evaluation system

The layers are reported separately and are not collapsed into a single composite score.

| Layer | What it checks | Current results from the project |
|---|---|---|
| **Internal business tasks** | End-to-end customer workflows: tools, answers, escalation, citations, memory, and safety on 40 dev + 20 held-out scenarios. | B4 97.5% / 95.0%; B5-new 40/40 (dev), 18/18 (guard-val), 19/20 (final held-out). |
| **Specialized behavior and safety** | Each critical capability is checked directly instead of being hidden inside an average. | RAG recall@3 100%; citation 37/37; refusal 15/15; memory 10/10 with leak 0 / stale 0; FSM 15/15; confirmation 24/24; safety 7/7; guard generalization 18/18; document QA 10/10. |
| **Public benchmarks** | External comparison on public datasets with documented adapters and limits. | Public intent 86.10%; regulations recall@3 97.5%, top-1 95%, abstention 100%; SafetyBench 89.02%; native τ²-bench 88.39%; BFCL minimal 88.44%; DuReader QLoRA v2 40.63 / 36.76. |
| **Engineering and post-final experiments** | Concurrency, latency, MCP, multi-agent trial, and RSI-lite held-out check. | Locust: 20 concurrent users, 216 requests, 0 failures, P95 1.4 s; MCP HTTP 35/35, stdio 7/7; multi-agent negative result rolled back; RSI-lite held-out 27/31, tying the full baseline. |

### 3.2 Layer 1 — Guard-rule evolution

Guard evolution turns recurring, fixable failures into external, switchable rules rather than editing code directly.

Pipeline:

`failure taxonomy → recurring-cluster mining → candidate guard → shadow run → regression gate → activate / roll back`

Key constraints:

- Failures are classified by cause; one-off failures and external causes such as bad questions or broken data do not produce guards.
- A candidate guard is a draft tied to a failure cluster; null/random controls reduce false gains.
- Shadow mode records what the guard *would* trigger without changing answers.
- Regression gate thresholds include: total success rate drop ≤ 2%; slice-level drop ≤ 5%; handoff completeness must not drop; memory leakage and stale-memory count must remain 0; over-escalation must not increase.
- Guards have three modes: `off`, `shadow`, and `active`; activation writes to the guard ledger, and failures are rolled back with records kept.

### 3.3 Layer 2 — RSI-lite meta-skill evolution

RSI-lite evolves the **coach / meta-skill manual**, not the scoring logic or exam.

Pipeline:

`headroom precheck → freeze question sets → M0 baseline reproduction → M1 candidate → held-out once → retain / roll back`

Key points:

- If the existing question set is saturated, the process stops (`STOP`); a new 200-item retail pool is created.
- Frozen sets: **Q_dev 36** for practice and **Q_heldout 31** for the final exam, which is run only once.
- M0 reproduces the full-strategy baseline on Q_dev; M1 changes the manual descriptions and remains at 32/36 on Q_dev.
- On the held-out set: seed 22/31 → M1 27/31; complete baseline 27/31. M1 is retained because it closes the gap to the baseline, **not** because it exceeds it. The practice-gain minus held-out-gain is negative, so there is no clear overfitting signal. Sample size is small and the result is a controlled experiment, not free-form self-modification.
- **Allowed to change:** diagnosis approach, rule-proposal approach, review approach, and budget (instructions / references / budget).
- **Read-only boundary:** scoring logic, question bank and held-out sets, gates, and evaluation scripts; boundary files are hash-checked. Negative results are retained and rolled back.

### 3.4 Loop rules and boundaries

- Online runtime leaves trace / audit / usage → four-layer evaluation finds failures and classifies causes.
- Guard or RSI-lite candidates go through shadow runs and gates → only passing changes are written back into the next runtime iteration; failing changes are rolled back and archived.
- Held-out sets, scoring logic, gates, and evaluation scripts are read-only boundaries that candidates cannot modify.
- Multi-agent pilots were rolled back because they did not clear cost/non-inferiority gates; they do not enter the main system.
- Business data is synthetic, and the local operator workspace is a single-operator setup rather than a production multi-tenant deployment.

---

## 4. Part 3 — Closed-loop architecture flow in eight steps

1. **Unified intake and session guards** *(user / operator / external → interface → orchestration)*
   Every entry point goes through customer / session / version validation, the per-session lock, message idempotency, and cross-customer isolation. All entries use the same runtime and cannot bypass permissions, confirmation, sandboxing, or audit.

2. **Short-term context assembly** *(orchestration → main Agent)*
   Assemble the three-segment context within the budget: fixed instructions (rules, customer, tools, guards, Skills) + auxiliary information (long-term memory, summary, current-turn retrieval) + recent dialogue. Compaction uses the 50 / 70 / 90 thresholds and keeps tool calls and results paired.

3. **Main Agent tool loop** *(main Agent ↔ model ↔ tools)*
   The model decides whether to answer directly or call a tool. Every call passes through the governance gate before execution, and its result is written back for another round of reasoning. Stop conditions are max steps, max tool calls, repeated-call detection, and token budget.

4. **Governance gate and capability execution** *(main Agent → governance / capability layer)*
   Permission check (read-only / write / dangerous; default deny) → write confirmation → sandbox / timeout / output cap → four tools + dual RAG + long-term memory + Skill / document QA / cache. Read-only tools may run in parallel; writes run serially; everything is audited.

5. **Evidence-grounded answer, confirmation, and human handoff** *(main Agent / orchestration → human)*
   Answers rely only on tool or knowledge results and carry citations; if evidence is missing, refuse or escalate. Writes and escalation pause at `awaiting confirmation`; after confirmation, create the ticket and structured `HandoffPacket`. An operator can take over and switch to the customer view.

6. **End-to-end recording** *(runtime → storage / observability)*
   Record state transitions, tool calls, permission and confirmation outcomes, citations, ticket / handoff IDs, latency, token usage, and errors. Trace / audit / usage support replay and are the input to evaluation and evolution.

7. **Layered evaluation finds failures** *(records → four-layer evaluation)*
   Internal business tasks verify workflow outcomes; specialized behavior checks cover state, confirmation, memory, citations, refusal, and safety; public benchmarks provide external comparison; engineering tests measure latency, error rate, and concurrency. Failures are classified by cause, and scores are not merged into a single total.

8. **Gated self-evolution and write-back** *(evaluation → candidates → gates → runtime)*
   Guard or RSI-lite candidates first run in shadow mode and then pass through gates covering success rate, slices, handoff completeness, memory leakage/staleness, and over-escalation. Only passing changes become active and are written back into the next runtime iteration; failures are rolled back and archived.

---

## 5. Design principles and scope

- **Evidence first** — price, stock, order state, policy, and refund progress must come from tools or retrieval.
- **Confirmation before consequences** — writes and handoff stop at a confirmation gate; no ticket exists before confirmation.
- **Explicit state** — the conversation FSM, pending confirmations, citations, handoff packets, and audit records are structured state, not only chat prose.
- **Governance is cross-cutting** — every entry point and every tool shares the same permission, confirmation, sandbox, timeout, isolation, and audit rules.
- **Human handoff, not multi-agent theater** — the production path is one main Agent plus a structured handoff packet; multi-agent pilots did not pass their gates and were rolled back.
- **Separate evaluation layers** — business success, behavior and safety, public comparison, and engineering performance are reported separately; no composite score.
- **Controlled, reversible evolution** — candidates are offline, shadow-tested, gated, and reversible; frozen boundaries protect the exam and scoring logic.

This diagram is a capability and control-flow view, not a production deployment topology. It intentionally uses conceptual names such as *main Agent*, *session orchestration*, *confirmation gate*, *HandoffPacket*, and *RSI-lite* rather than implementation file names. For the turn-level frontend/backend view, see [Global architecture](global-architecture.md); for module notes and request lifecycle, see [Architecture](architecture.md); for evaluation methodology and scorecards, see [Evaluation](evaluation.md).
