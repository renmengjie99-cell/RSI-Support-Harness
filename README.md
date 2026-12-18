# SupportLoop

**SupportLoop** is a customer-service agent runtime built on top of the [CoreCoder](https://github.com/he-yufeng/CoreCoder) agent harness. It keeps CoreCoder's agent loop, tool protocol, permissions, context management, and trace foundation, and adds a domain layer for customer service: RAG with citations, cross-session memory, explicit conversation FSM, human handoff, guarded tool execution, auditable guard evolution, MCP, Skills, and FastAPI/SSE interfaces.

> Engineering learning project / reproducible research harness. Not a production deployment. All numbers come from local JSON results and are reported per benchmark, without a synthetic total score.

## Highlights

- **Agent runtime**: CoreCoder loop + `supportloop` domain layer (`runtime/`, `tools/`, `memory/`, `rag/`, `guards/`, `evolve/`, `skills/`, `interfaces/`).
- **Evidence-first RAG**: policy/product knowledge retrieval with `[KB#...]` / `[P#...]` citations, vector + keyword backends, dual-KB option.
- **Long-term memory**: cross-session facts with provenance, leak/stale guards, and customer isolation.
- **Controlled workflow**: strict conversation FSM, persistent pending confirmations, idempotency, per-session lock, HandoffPacket.
- **Governance**: permission levels, audit log, sandbox policy, tool `side_effect/read_only/timeout_s` metadata, executor concurrency rules.
- **Guard evolution**: taxonomy → mine → propose → shadow → gate → ledger → active, with held-out protection.
- **Interfaces**: FastAPI `/chat` + `/chat/stream` SSE, Streamlit single-page demo, MCP stdio and MCP over HTTP (Bearer auth, confirm/cancel, audit).
- **Post-final research**: RSI-lite meta-skill optimization; multi-agent pilot recorded as a negative result and rolled back.

## Architecture

```mermaid
flowchart TD
    U[User / Web / MCP / Channel] --> I[FastAPI / SSE / Streamlit / ChannelAdapter]
    I --> S[CustomerServiceSession]
    S --> H[CoreCoder harness: Agent loop + Tool + Permission + Context + Trace]
    H --> CS[SupportLoop domain pack]
    H --> DOC[Document domain pack]
    CS --> KB[(Policy KB / vector store)]
    CS --> MEM[(Memory store)]
    CS --> G[Guards / FSM / confirmation / handoff]
    DOC --> DD[(Doc index / DOC# citations)]
```

| Layer | Responsibility |
|---|---|
| `corecoder/` | Upstream fork: agent loop, tool base, context, permission, session. |
| `supportloop/runtime/` | Session orchestration, FSM, confirmation, policy, handoff, audit, trace. |
| `supportloop/tools/` | Customer-service tools: `query_product`, `query_order`, `search_kb`, `escalate`; tool executor. |
| `supportloop/memory/` | SQLite fact store and extractor. |
| `supportloop/rag/` | Embedders (DashScope `text-embedding-v4` / local hash fallback) and local vector store. |
| `supportloop/guards/` | YAML guard loader, active/history/candidate sets, shadow stats. |
| `supportloop/evolve/` | Guard evolution pipeline and RSI-lite meta-skill infrastructure. |
| `supportloop/skills/` | Skill definitions and loader. |
| `supportloop/interfaces/` | FastAPI/SSE, channel adapter, Streamlit demo, CLI entry. |
| `mcp/` | MCP stdio server + HTTP gateway/server. |
| [`web/`](web/README.md) | Local React workspace, assistant-ui chat and FastAPI adapter. |
| `evals/` | Internal scenarios, G13 behavior evals, public benchmarks, RSI pools, results. |

## Results at a glance

### Internal benchmark (synthetic, business acceptance)

| Item | Result |
|---|---:|
| B4 dev / held-out | 39/40 = 97.5% / 19/20 = 95.0% |
| B5-new dev / guard-val / final-heldout | 40/40 / 18/18 / 19/20 |
| Internal held-out ×3 | 20/20 ×3 |
| RAG recall@3 dev / held-out | 100% / 100% |
| Memory | 10/10; leak=0, stale=0 |
| Document domain pack | 10/10 |
| Citation / refusal final audit | 37/37 = 100% / 15/15 = 100% |

### G13 behavior evaluations

| Check | Result |
|---|---:|
| Strict FSM | 15/15 |
| Confirmation persistence / timeout / duplicate / cross-session | 24/24 |
| Safety matrix | 7/7 |
| B5 generalization guard-val | 18/18 |

### Public benchmark layer (separate tables, no composite score)

| Suite | Result | Note |
|---|---:|---|
| Public intent full (13,607) | 86.10% | public-test 85.41% |
| Public tool (lossy τ²→CS mapping, public-test 40) | 10.0% ×3 | diagnostic only |
| Public regulations (55 queries) | recall@3 97.5%, top1 95.0%, abstention 100% | ×3 identical |
| SafetyBench full (11,435) | 89.02% | general MCQ, not official submission |
| τ²-bench native retail (112) | 88.39% | not official leaderboard |
| BFCL v4 minimal (640) | 88.44% | subset adapter |
| DuReader dev 9,437 (Qwen2.5-7B QLoRA v2) | ROUGE-L 40.63 / BLEU-4 36.76 | test has no local labels |
| Locust (20 concurrent, real LLM) | P95 1,400 ms | local `/chat`, 216 requests, 0 failures |

### Post-final

| Experiment | Outcome |
|---|---|
| MCP over HTTP | Implemented: Bearer auth, `/mcp`, `/confirm`, `/cancel`, health; stdio regression preserved. |
| Multi-agent pilot | Negative result and rollback. Part 1 all-skills mean +5.0 tasks but +15.19% prompt tokens; Part 2 cost -30.24% but TSR non-inferiority failed. |
| RSI-lite | Stage A–E complete; Q_heldout 22/31 → 27/31; held-out gap -0.3334; RETAIN_M1, ties baseline (not exceeded). |
| Web frontend | [Local workspace](web/README.md) with orders, citations and handoff. Production authentication and tenant isolation remain open. |

## Quick start

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -e ".[dev,evals]"
cp .env.example .env
python scripts/demo.py
```

Run the API:

```bash
uvicorn supportloop.interfaces.api:app --host 127.0.0.1 --port 8000
```

Run MCP over HTTP (requires `MCP_HTTP_TOKEN`):

```bash
set MCP_HTTP_TOKEN=change-me   # PowerShell: $env:MCP_HTTP_TOKEN="change-me"
python -m mcp.http_server
```

Run tests:

```bash
pytest -q tests
python -m compileall -q corecoder supportloop mcp
```

## Repository layout

```text
supportloop-agent/
├── corecoder/                  # upstream CoreCoder fork
├── supportloop/                # domain layer
│   ├── runtime/ tools/ memory/ rag/
│   ├── guards/ evolve/ skills/ routes/
│   ├── domain/                 # document domain pack
│   └── interfaces/             # FastAPI/SSE, channel, Streamlit, CLI
├── mcp/                        # stdio and HTTP MCP
├── web/                        # React frontend and local FastAPI adapter
├── evals/                      # scenarios, behavior, RSI, public suite, results
├── data/mock/                  # synthetic mock data
├── configs/ kb/ scripts/ tests/
├── docs/                       # design, experiments, post-final notes
├── reports/                    # final report, scorecards
├── assets/ .github/
├── pyproject.toml Makefile docker-compose.yml
└── README.md LICENSE NOTICE .env.example .gitignore
```

## Documents

- [Architecture](docs/architecture.md)
- [Evaluation](docs/evaluation.md)
- [Public scorecard](docs/public-scorecard.md)
- [Security and governance](docs/security.md)
- [Limitations](docs/limitations.md)
- [Roadmap](docs/roadmap.md)
- [Experiments](docs/experiments/)
- [Post-final notes](docs/post-final/)
- [Final report](reports/final_report.md)

## Attribution and license

SupportLoop is a fork of CoreCoder (MIT). See `NOTICE` and `LICENSE`. Original CoreCoder copyright belongs to Yufeng He; SupportLoop additions are maintained in this repository.
