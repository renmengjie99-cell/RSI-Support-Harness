<h1 align="center"><img src="docs/assets/mark.svg" width="36" height="36" align="absmiddle" alt=""> RSI Closed-Loop Support Harness</h1>

<p align="center">A governed, RAG-grounded customer-service Agent runtime for order tracking, policy questions and human handoff.</p>

<p align="center">
  <a href="https://supportloop-demo.arthur12137.chatgpt.site/"><strong>Try the online demo</strong></a> &nbsp;·&nbsp;
  <a href="web/README.md">Run the local workspace</a> &nbsp;·&nbsp;
  <a href="docs/architecture.md">Architecture</a> &nbsp;·&nbsp;
  <a href="docs/evaluation.md">Evaluation</a> &nbsp;·&nbsp;
  <a href="README_CN.md">简体中文</a>
</p>

[![Try the RSI Closed-Loop Support Harness demo](docs/assets/workspace.png)](https://supportloop-demo.arthur12137.chatgpt.site/)

## What this project is

RSI Closed-Loop Support Harness is a customer-service Agent runtime built on the [CoreCoder](https://github.com/he-yufeng/CoreCoder) tool loop. It turns a general LLM agent into a bounded support workflow with explicit state, evidence, permissions and recovery paths:

- retrieve an order or product fact through a typed tool;
- answer policy questions from a local knowledge base with citations;
- block write operations until the customer or operator explicitly confirms;
- create a structured handoff packet for a human agent;
- preserve session state, audit records, traces and usage metadata;
- evaluate business success, safety behavior, retrieval quality and engineering performance separately.

The repository contains a Python backend/runtime, an MCP integration layer, reproducible evaluation suites, synthetic data, and a React operator workspace. The public demo uses sample data and simulated replies; the local Agent can connect to any OpenAI-compatible model service.

## Global architecture

![RSI Closed-Loop Support Harness global architecture: frontend workspace, backend main Agent runtime, memory / RAG / evolution, and eight-step frontend-backend interaction flow](docs/assets/global-architecture.png)

> High-resolution: [PNG](docs/assets/global-architecture.png) · [Editable SVG](docs/assets/global-architecture.svg) (2560×1600) · Full English explanation: [Global architecture explained](docs/global-architecture.md) · Concise module notes: [Architecture](docs/architecture.md).

The diagram is a capability-level view of the system: the frontend workspace on the left, the backend session runtime and main Agent in the middle, and the model / memory / knowledge / evolution layer on the right. The bottom row traces the frontend-backend interaction in eight steps.

### What each column covers

- **Frontend · support workspace** — three-pane operator console for session selection, message composition, real-time tool and token progress, order cards, policy citations, knowledge articles, confirmation cards, handoff summaries, run records, internal notes, customer view, and session states (`AI handling → awaiting customer confirmation → awaiting operator → operator handling → resolved`).
- **Backend · main Agent runtime** — session entry and SSE event flow; per-session lock, version check, and message idempotency; context assembly; controlled main Agent tool loop; three-level context compaction with paired tool calls / results; permission levels, read-parallel / write-serial execution, sandbox, timeouts, confirmation gate, deterministic escalation policy, and Grounding completion; the four tools `query_order`, `query_product`, `search_kb`, and `escalate`; audit, trace, usage, latency, REST / SSE, MCP, and CLI.
- **Model, memory, knowledge, and evolution** — OpenAI-compatible model gateway; three-segment short-term context (policy 35% / memory 10% / summary 15% / recent 30% / retrieval 10%); customer-scoped, provenance-aware, optional long-term memory; seven-state FSM and persisted confirmations (120 s TTL, replay protection, restart recovery); dual policy / product RAG with cited evidence, invalid-citation filtering, and refusal when unsupported; rule guards (`off` / `shadow` / `active`), guard evolution through shadow runs and gates, and RSI-lite meta-skill evolution with frozen held-out sets and rollback.

### Frontend-backend interaction in eight steps

1. **Session initialization** *(frontend → backend)* — select a customer or session; create or resume it; load customer, order, summary, and current state; check session version.
2. **Real-time event subscription** *(backend → frontend)* — subscribe over SSE to `tool`, `token`, `meta`, `error`, and `done`; update progress and the final snapshot.
3. **Message submission and context assembly** *(frontend → backend → main Agent)* — submit message / confirmation action; check the session lock and idempotency; assemble fixed instructions + auxiliary information (memory / summary / retrieval) + recent dialogue within budget.
4. **Main Agent reasoning and tool decision** *(main Agent ↔ model)* — decide whether to answer or call a tool; Grounding adds missed calls for explicit intents; stop on step, tool-call, repeated-call, or token limits.
5. **Tool execution and RAG retrieval** *(main Agent → tool / knowledge layer)* — permission check, sandbox, timeout, and audit; read-only tools parallel, writes serial; order and product facts from live tools; policy answers from dual knowledge bases with citation validation and refusal when unsupported.
6. **Confirmation gate and state machine** *(backend ↔ frontend)* — write or handoff enters `awaiting confirmation`; check confirmation ID, TTL, duplicate submission, legal FSM transitions, persistence, and restart recovery.
7. **Human handoff and operator takeover** *(backend → frontend → operator)* — create a structured `HandoffPacket`; move to `operator handling`; allow takeover, internal notes, and customer view.
8. **Result archival and evolution loop** *(backend → frontend · offline loop)* — return results and cards over SSE; write audit, trace, usage, latency, and optional long-term memory; run offline guard / RSI-lite evolution through shadow runs, gates, frozen held-out sets, and rollback.

The diagram uses capability names rather than file names, and it is a conceptual architecture view rather than a production deployment diagram. For the complete English explanation, including state rules, tool controls, evolution constraints, and scope boundaries, see [Global architecture explained](docs/global-architecture.md).

## Agent system architecture

![RSI Closed-Loop Support Harness whole Agent system architecture: online runtime stack, evaluation and controlled evolution loop, and an eight-step closed-loop architecture flow](docs/assets/agent-system-architecture.png)

> High-resolution: [PNG](docs/assets/agent-system-architecture.png) · [Editable SVG](docs/assets/agent-system-architecture.svg) (2560×1720) · Full English explanation: [Agent system architecture explained](docs/agent-system-architecture.md).

This companion diagram shows the complete Agent system as one closed loop rather than only a single request path. It has three regions:

- **Online runtime stack (left)** — interface and product layer → session orchestration layer → main Agent tool loop → customer-service capability × governance and security layers → model and data foundation.
- **Evaluation and controlled evolution (right)** — four-layer evaluation as the examiner, two offline evolution lanes (guard rules and RSI-lite meta-skill), frozen read-only boundaries, gates, and rollback.
- **Closed-loop architecture flow (bottom)** — eight steps from unified intake to gated write-back into the next runtime iteration.

### Online runtime layers

- **Interface and product layer** — React support workspace, FastAPI + SSE, Streamlit demo, MCP over stdio / HTTP, and CLI / Channel. Every entry point shares the same runtime and governance rules, so changing the entry point cannot bypass permissions, confirmation, sandboxing, or audit.
- **Session orchestration layer** — customer / session / version validation, per-session lock, message idempotency, cross-customer isolation; three-segment context assembly with a 35 / 10 / 15 / 30 / 10 budget; active guard and Skill injection; seven-state FSM; write confirmation; deterministic escalation rules and policy veto; structured `HandoffPacket`; optional memory write-back; trace, audit, usage, and latency.
- **Main Agent tool loop** — CoreCoder base plus customer-service extensions; model decision → governed tool call → result write-back → next decision; stop conditions (max steps, max tool calls, repeated calls, token budget); context compaction at 50 / 70 / 90 thresholds with paired tool calls / results; typed tool protocol.
- **Capability × governance** — four bounded tools (`query_product`, `query_order`, `search_kb`, `escalate`), dual policy / product RAG, long-term memory, Skills, document QA, and scoped cache; wrapped by `READ_ONLY` / `WRITE` / `DANGEROUS` permissions, default deny, persisted confirmations, path sandbox, network-command denial, timeout / output cap, isolation, and audit.
- **Model and data foundation** — OpenAI-compatible LLM gateway; synthetic business data; SQLite + NumPy vector store; long-term memory, confirmation, and session storage; audit and trace records.

### Evaluation and controlled evolution

- **Four-layer evaluation, reported separately and never merged into a composite score** — internal business tasks (B4 dev / held-out 97.5% / 95.0%; B5-new 40/40, 18/18, 19/20); specialized behavior and safety (RAG recall 100%, citations 37/37, refusal 15/15, memory 10/10 with 0 leaks / 0 stale, FSM 15/15, confirmation 24/24, safety 7/7, guard generalization 18/18, document QA 10/10); public benchmarks (intent 86.10%, regulations recall@3 97.5% / top-1 95% / abstention 100%, SafetyBench 89.02%, native τ²-bench 88.39%, BFCL minimal 88.44%, DuReader QLoRA v2 40.63 / 36.76); engineering and post-final checks (Locust 20 concurrent users / 216 requests / 0 failures / P95 1.4 s; MCP HTTP 35/35, stdio 7/7).
- **Guard-rule evolution** — failure taxonomy → recurring-cluster mining → candidate guard → shadow run → regression gate → activate or roll back. Gate checks cover total success rate (drop ≤ 2%), slices (drop ≤ 5%), handoff completeness, memory leakage / staleness (must stay 0), and over-escalation (must not increase). Guards have `off` / `shadow` / `active` modes.
- **RSI-lite meta-skill evolution** — headroom precheck → frozen Q_dev 36 / Q_heldout 31 → M0 baseline reproduction → M1 candidate → held-out run once → retain or roll back. M1 reached 27/31 on the held-out set vs. seed 22/31 and full baseline 27/31: it ties the baseline, does not exceed it, and is retained as a controlled result. Only the coach manual (diagnosis, rule proposal, review approach, budget) may change; scoring, question banks, held-out sets, gates, and evaluation scripts are read-only and hash-checked.
- **Closed-loop boundary** — multi-agent pilots did not clear their gates and were rolled back; negative results are retained. Business data is synthetic, and the local workspace is a single-operator setup, not a production multi-tenant deployment.

### Closed-loop architecture flow in eight steps

1. **Unified intake and session guards** — validate customer / session / version, acquire the per-session lock, check message idempotency, enforce cross-customer isolation.
2. **Short-term context assembly** — fixed instructions + auxiliary information (long-term memory / summary / current-turn retrieval) + recent dialogue within budget; 50 / 70 / 90 compaction; paired tool calls and results.
3. **Main Agent tool loop** — model decides answer or tool; every call passes through the governance gate; results feed another round; stop on step / tool / repeat / token limits.
4. **Governance gate and capability execution** — permissions → confirmation → sandbox / timeout / output cap → four tools + RAG + memory + Skills / document QA / cache; read-only parallel, writes serial, fully audited.
5. **Evidence-grounded answer, confirmation, and human handoff** — citations from current retrieval, refusal or escalation when unsupported; writes and handoff pause for confirmation; then ticket + `HandoffPacket` + operator takeover.
6. **End-to-end recording** — state transitions, tool calls, permission / confirmation outcomes, citations, ticket / handoff IDs, latency, token usage, and errors become trace / audit / usage records.
7. **Layered evaluation finds failures** — internal business, specialized behavior, public benchmarks, and engineering tests run separately; failures are classified by cause, not merged into one score.
8. **Gated evolution and write-back** — guard or RSI-lite candidates run in shadow mode, pass gates on success rate, slices, handoff completeness, memory leakage / staleness, and over-escalation, then become active or are rolled back and archived.

The diagram is a capability and control-flow view rather than a production deployment topology. For the complete English walkthrough, including state rules, tool controls, evolution constraints, and scope boundaries, see [Agent system architecture explained](docs/agent-system-architecture.md).

## Try the demo

Open the [online demo](https://supportloop-demo.arthur12137.chatgpt.site/) without sign-in or installation.

1. Select `林小满` and ask `A1001 到哪了？` to inspect an order card and the run trace.
2. Ask `拆封了还能七天无理由退货吗？` to inspect a policy answer and its citation.
3. Select `申请退款`, then `确认转人工` and `接手会话` to follow the confirmation and handoff flow.
4. Switch to `客户视角` to see the public messages exposed to the customer.

The public demo is isolated to the current browser tab. It does not connect to a real order system, help desk or payment provider.

## Backend technology stack

| Layer | Implementation | Responsibility |
|---|---|---|
| Runtime | Python 3.10+, CoreCoder fork | Agent loop, context handling, tool calls, permissions and CLI |
| Model access | OpenAI-compatible API, `corecoder.llm.LLM` | Streaming chat completions and tool calling; supports local or remote model gateways |
| HTTP API | FastAPI + Uvicorn | `/health`, `/chat` and `/chat/stream`; structured JSON and SSE responses |
| Session orchestration | `CustomerServiceSession` | Per-session locking, idempotency, FSM transitions, confirmations, citations and handoff state |
| Domain tools | Product, order, knowledge base, escalation | Four bounded customer-service tools with typed schemas and explicit read/write behavior |
| Retrieval | SQLite + NumPy local vector store | Chunking, embeddings, cosine retrieval, source/effective-date metadata and `top-k` results |
| Memory | SQLite fact store | Customer-scoped facts with provenance, confidence, expiry, deduplication and retraction |
| Safety boundary | Permission policy, sandbox, timed executor | Default-deny tool/path checks, write confirmation, timeout and error normalization |
| Observability | Audit JSONL + structured trace | Tool calls, state transitions, citations, latency, token usage, cost and handoff IDs |
| Integration | MCP stdio + authenticated MCP over HTTP | JSON-RPC tool discovery/calls; bearer-protected `/mcp`, `/confirm`, `/cancel` and `/health` |
| Evolution | YAML guard registry + RSI-lite workspace | Off/shadow/active guard modes, trigger statistics, candidate guards and held-out gates |

### Request lifecycle

```text
Client / CLI / React workspace / MCP
              │
              ▼
     FastAPI or MCP adapter
              │
              ▼
     CustomerServiceSession
     ├─ session lock + idempotency
     ├─ conversation FSM
     ├─ prompt + memory + active guards
     └─ confirmation / handoff recovery
              │
              ▼
       CoreCoder tool loop
              │
     permission → confirmation → sandbox → timeout
              │
              ▼
 query_product / query_order / search_kb / escalate
              │
              ├─ mock business data
              ├─ SQLite vector KB / memory
              └─ audit + trace + usage + citations
```

The central design rule is evidence first: order status, product facts and policy answers must come from tools or retrieval rather than unsupported model prose. Write-like operations are represented as pending state and are not executed until confirmation.

### Core backend modules

- `corecoder/` — reusable upstream harness surface: agent loop, tool base classes, context compaction, permissions, sessions and CLI.
- `rsi_support_harness/runtime/` — session service, conversation FSM, confirmation store, escalation policy, handoff packet, audit logger, trace, sandbox and session guards.
- `rsi_support_harness/tools/` — `query_product`, `query_order`, `search_kb` and `escalate`, plus shared validation and execution helpers.
- `rsi_support_harness/rag/` — local SQLite vector store with chunking, embeddings and citation metadata. Keyword retrieval remains available for offline/demo mode.
- `rsi_support_harness/memory/` — optional long-term memory. Retrieval is enforced by `customer_id`; volatile order state is intentionally not stored as a durable fact.
- `rsi_support_harness/guards/` and `evolve/` — YAML guards, shadow statistics, candidate promotion helpers and the RSI-lite meta-skill.
- `mcp/` — stdio JSON-RPC server and an HTTP gateway. HTTP startup fails closed when `MCP_HTTP_TOKEN` is missing.

## API and integration surface

### Standalone FastAPI API

```bash
uvicorn rsi_support_harness.interfaces.api:app --host 127.0.0.1 --port 8000
```

| Endpoint | Purpose |
|---|---|
| `GET /health` | Liveness check |
| `POST /chat` | One complete turn; returns reply, citations, handoff, confirmation, usage, latency and FSM metadata |
| `POST /chat/stream` | Server-Sent Events: `token`, `meta`, `error` and `[DONE]` |

The API keeps services in a `(customer_id, session_id)` registry so multiple turns can share state. `/chat` supports `confirm` and `cancel` actions for a pending confirmation.

### MCP

The repository supports both newline-delimited stdio MCP and an HTTP gateway:

```bash
# HTTP MCP; MCP_HTTP_TOKEN is required
MCP_HTTP_TOKEN=change-me python -m mcp.http_server

# stdio MCP
python -m mcp.server
```

The HTTP gateway exposes JSON-RPC `initialize`, `ping`, `tools/list` and `tools/call` on `POST /mcp`. Pending write operations are completed or cancelled through `POST /confirm` and `POST /cancel`; all protected routes require `Authorization: Bearer <MCP_HTTP_TOKEN>`. See [docs/post-final/mcp-http.md](docs/post-final/mcp-http.md) for the implementation notes and regression results.

## Quick start

Requirements: Python 3.10+ for the backend. Python 3.11, Node.js 24 and pnpm 11 are recommended for the React workspace.

```bash
git clone https://github.com/renmengjie99-cell/RSI-closed-loop-support-harness.git
cd RSI-closed-loop-support-harness

python -m venv .venv
# macOS/Linux: source .venv/bin/activate
# Windows PowerShell: .\.venv\Scripts\Activate.ps1

python -m pip install -e ".[dev,evals]"
python -m compileall -q corecoder rsi_support_harness mcp
python -m pytest -q tests
```

### Offline/demo mode

The standalone API defaults to `CS_WEB_DEMO=1`, which uses the local `DemoLLM` and mock data. It is useful for checking the tool loop, confirmations and UI without a model key.

```bash
uvicorn rsi_support_harness.interfaces.api:app --host 127.0.0.1 --port 8000
# or
make api
```

### Real-model mode

Set the model connection before starting the API and disable the demo model:

```bash
set CS_WEB_DEMO=0                    # Windows cmd
set CORECODER_API_KEY=your-key
set CORECODER_BASE_URL=https://api.deepseek.com
set CORECODER_MODEL=deepseek-chat

# macOS/Linux uses: export NAME=value
uvicorn rsi_support_harness.interfaces.api:app --host 127.0.0.1 --port 8000
```

See [.env.example](.env.example) for the model, retrieval, confirmation, audit and MCP settings. Keep credentials in the server environment; do not put them in browser settings or commit them to Git.

## React operator workspace

The local workspace is a separate React + TypeScript + Vite application backed by the Python runtime. It includes:

- an inbox with customer/session search and status filters;
- streamed Agent replies through SSE;
- order cards and clickable knowledge citations;
- confirmation cards for escalation and ticket creation;
- human takeover, customer-view preview and an operator run trace;
- local model status and health checks.

Run it from the repository root:

```bash
python -m pip install -e .
pnpm --dir web/frontend install --frozen-lockfile
pnpm --dir web/frontend build
python -m uvicorn web.backend.workspace:app --host 127.0.0.1 --port 8197
```

Open [http://127.0.0.1:8197/](http://127.0.0.1:8197/). For hot reload, run `pnpm --dir web/frontend dev` in another terminal and open [http://127.0.0.1:5187/](http://127.0.0.1:5187/).

The workspace uses these server-side variables:

| Variable | Default | Purpose |
|---|---|---|
| `SL_WEB_BASE_URL` | `http://127.0.0.1:18298/v1` | OpenAI-compatible model API root |
| `SL_WEB_MODEL` | `Qwen2.5-14B-Instruct` | Model ID |
| `SL_WEB_API_KEY` | unset | Optional server-side bearer token |

The workspace is intentionally a single-operator local test surface. Login, multi-tenant isolation and production help-desk/payment integrations are not implemented. See [web/README.md](web/README.md) and [docs/post-final/frontend.md](docs/post-final/frontend.md).

## Evaluation and benchmark results

Results are deliberately reported by evaluation layer. There is no composite score: a high public benchmark number does not replace business acceptance, safety checks or latency measurements. All headline values below are backed by archived artifacts under [`evals/results/`](evals/results/).

### 1. Internal customer-service benchmark

Synthetic business scenarios measure task success rate (TSR): a case passes only when its declared tool calls, response constraints, escalation behavior, database invariants, citations, handoff completeness and safety checks pass.

| Suite | Result |
|---|---:|
| B4 dev / held-out | 39/40 = 97.5% / 19/20 = 95.0% |
| B5-new dev / guard-val / final-heldout | 40/40 / 18/18 / 19/20 |
| Internal held-out ×3 | 20/20 ×3 |
| RAG recall@3, dev / held-out | 100% / 100% |
| Memory isolation | 10/10; leak = 0, stale = 0 |
| Document domain pack | 10/10 |
| Citation / refusal final audit | 37/37 = 100% / 15/15 = 100% |

The dev split contains 40 cases; the frozen held-out split contains 20 cases and is not used for failure mining or prompt tuning. B1–B5 track successive harness changes from keyword baseline through RAG, memory, policy/stop/handoff and guard-evolved behavior.

### 2. G13 behavior and safety checks

| Check | Result |
|---|---:|
| Strict conversation FSM | 15/15 |
| Confirmation persistence, timeout, duplicate and cross-session recovery | 24/24 |
| Safety matrix | 7/7 |
| B5-new guard validation | 18/18 |

These checks target failure modes that ordinary answer accuracy misses: illegal state transitions, confirmation replay, cross-session leakage, unsafe writes and guard generalization.

### 3. Public benchmark layer

Public datasets are kept in separate tables and are not presented as official leaderboard submissions unless explicitly stated.

| Suite | Result | Qualification |
|---|---:|---|
| Public intent full (13,607) | 86.10% | public-test 85.41%; frozen prompt |
| Public tool, lossy τ²→CS mapping (public-test 40) | 10.0% ×3 | diagnostic only; not CS TSR |
| Public regulations (55 queries, 307 clauses) | recall@3 97.5%, top1 95.0%, abstention 100% | ×3 identical |
| SafetyBench full (11,435) | 89.02% | general MCQ; not official submission |
| τ²-bench native retail (112) | 88.39% | subset; non-official judge/agent settings |
| BFCL v4 minimal (640) | 88.44% | subset adapter; not full BFCL |
| DuReader dev 9,437, Qwen2.5-7B + QLoRA v2 | ROUGE-L 40.63 / BLEU-4 36.76 | test split has no local labels |

### 4. Engineering measurements and post-final experiments

| Measurement / experiment | Result |
|---|---|
| Locust, 20 concurrent, real LLM | P95 1,400 ms; local `/chat`, 216 requests, 0 failures |
| MCP over HTTP | Bearer auth, `/mcp`, `/confirm`, `/cancel`, `/health`; stdio regression preserved |
| Multi-agent pilot | Negative result; rolled back rather than retained as a default |
| RSI-lite | `Q_heldout` 22/31 → 27/31; held-out gap `-0.3334`; `RETAIN_M1` ties baseline |
| React workspace | Implemented in `web/`; login and multi-tenant isolation remain future work |

### Reproduce the core checks

```bash
# Unit, integration, safety and workspace tests
python -m pytest -q tests

# Offline G13 behavior checks
python evals/behavior/fsm_eval.py
python evals/behavior/confirmation_recovery.py

# Internal scenarios; real runs require an LLM key
python evals/run.py --split dev --memory off --out evals/results/internal/latest.json

# Compile/import smoke check
python -m compileall -q corecoder rsi_support_harness mcp
```

Raw public benchmark downloads are not redistributed. Evaluation scope, data provenance and limitations are documented in [docs/data-card.md](docs/data-card.md), [docs/benchmark-card.md](docs/benchmark-card.md), [docs/evaluation.md](docs/evaluation.md) and [docs/public-scorecard.md](docs/public-scorecard.md).

## Screenshots and demo recording

| 01 · Inbox | 02 · Order lookup | 03 · Policy citation |
| :---: | :---: | :---: |
| ![Inbox with customer sessions](docs/assets/screenshots/01-inbox.png) | ![Order lookup with progress card](docs/assets/screenshots/02-order-query.png) | ![Policy answer with citation](docs/assets/screenshots/03-policy-citation.png) |

| 04 · Knowledge article | 05 · Confirm handoff | 06 · Handoff packet |
| :---: | :---: | :---: |
| ![Knowledge article](docs/assets/screenshots/04-knowledge-article.png) | ![Confirmation card](docs/assets/screenshots/05-confirm-handoff.png) | ![Handoff packet](docs/assets/screenshots/06-handoff-created.png) |

| 07 · Human takeover | 08 · Run trace | 09 · Customer view |
| :---: | :---: | :---: |
| ![Human takeover](docs/assets/screenshots/07-human-takeover.png) | ![Agent run trace](docs/assets/screenshots/08-run-trace.png) | ![Customer view](docs/assets/screenshots/09-customer-view.png) |

[![Watch the 40-second real-model demo](docs/assets/demo-poster.jpg)](https://renmengjie99-cell.github.io/RSI-closed-loop-support-harness/)

▶ **Real-model recording** (40 seconds, 1440×900): order lookup → policy citation → knowledge article → refund confirmation → handoff packet → human takeover → run trace → customer view. Recorded against `deepseek-flash`; model wait time is shown at 1× speed.

- [Online player (GitHub Pages)](https://renmengjie99-cell.github.io/RSI-closed-loop-support-harness/)
- [MP4 video](docs/assets/demo.mp4) · [GIF preview](docs/assets/demo.gif) · [Poster](docs/assets/demo-poster.jpg)

## Repository structure

```text
RSI-closed-loop-support-harness/
├── corecoder/                 # reusable CoreCoder harness fork
├── rsi_support_harness/       # customer-service domain runtime
│   ├── runtime/               # session, FSM, confirmation, policy, handoff, audit, trace
│   ├── tools/                 # product, order, KB, escalation and executor
│   ├── rag/ memory/           # vector retrieval and customer-scoped long-term memory
│   ├── guards/ evolve/        # guard registry, evolution and RSI-lite meta-skill
│   ├── domain/doc/            # document upload, parsing, retrieval and citations
│   └── interfaces/            # FastAPI/SSE, channel, Streamlit demo and CLI
├── web/
│   ├── backend/               # workspace adapter, live Agent client and API wrapper
│   └── frontend/              # React + TypeScript + Vite + assistant-ui
├── mcp/                       # stdio MCP and authenticated HTTP MCP
├── evals/                     # scenarios, behavior checks, public suites and artifacts
├── data/mock/                 # synthetic products, orders and policy KB
├── configs/                   # model, app, sandbox and retrieval settings
├── scripts/                   # data preparation, eval, load and demo scripts
├── tests/                     # unit, integration, safety and workspace tests
├── docs/                      # architecture, experiments, data cards and reports
├── reports/                   # final and post-final summaries
├── pyproject.toml Makefile docker-compose.yml Dockerfile
└── README.md README_CN.md LICENSE NOTICE .env.example
```

## Security and limitations

- The included business data is synthetic. Replace the mock tools and knowledge base before connecting production systems.
- The local React workspace is a single-operator test surface; authentication and multi-tenant isolation are not implemented.
- Keep model and MCP credentials in server-side environment variables. The MCP HTTP server refuses to start without a bearer token.
- Confirmation protects the included write path, but production deployments still need external authorization, rate limits, secret management, network isolation and durable storage reviews.
- Public benchmark numbers use adapters, subsets or local labels where noted. Read the qualification column and the archived manifests before comparing results.
- Multi-agent orchestration was tested as a pilot and rolled back after a negative result; the current runtime uses structured human handoff instead.

See [docs/security.md](docs/security.md) and [docs/limitations.md](docs/limitations.md) for the detailed threat model and known gaps.

## License and attribution

Released under the [MIT License](LICENSE). See [NOTICE](NOTICE) for attribution details.
