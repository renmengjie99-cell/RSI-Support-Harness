<h1 align="center"><img src="docs/assets/mark.svg" width="36" height="36" align="absmiddle" alt=""> RSI Closed-Loop Support Harness</h1>

<p align="center">A customer service agent for order tracking, policy questions and human handoff.</p>

<p align="center">
  <a href="https://supportloop-demo.arthur12137.chatgpt.site/"><strong>Try the online demo</strong></a> &nbsp;·&nbsp;
  <a href="web/README.md">Local Agent setup</a> &nbsp;·&nbsp;
  <a href="docs/assets/RSI-CLSH-Demo.zip?raw=true">Download offline demo</a> &nbsp;·&nbsp;
  <a href="README_CN.md">简体中文</a>
</p>

[![Try the RSI Closed-Loop Support Harness demo with sample orders and policies](docs/assets/workspace.png)](https://supportloop-demo.arthur12137.chatgpt.site/)

## Try it

Open the demo or click the screenshot. No sign-in or installation is required.

- **Track an order** — Select 林小满 and ask `A1001 到哪了？`. Click the order card or a policy citation to inspect the details.
- **Try a handoff** — Select **申请退款** (request a refund), **确认转人工** (confirm) and **接手会话** (take over). Switch to **客户视角** to see the customer's view.

The public demo uses sample data and simulated replies. Sharing the link leaves your conversation in your own tab. The [real Agent](web/README.md) runs locally against your own model service.

## Demo video

[![Watch the 40-second RSI Closed-Loop Support Harness real-model demo](docs/assets/demo-poster.jpg)](https://renmengjie99-cell.github.io/rsi-closed-loop-support-harness/)

▶ **Real-model recording** (40 seconds, 1440×900): order lookup → policy citation → knowledge article → refund confirmation → handoff packet → human takeover → run trace → customer view. Recorded against `deepseek-flash`; model wait time is shown at 1× speed.

- [Online player (GitHub Pages)](https://renmengjie99-cell.github.io/rsi-closed-loop-support-harness/)
- [MP4 video](docs/assets/demo.mp4)
- [GIF preview](docs/assets/demo.gif)
- [Poster](docs/assets/demo-poster.jpg)

## Screenshots

| 01 · Inbox | 02 · Order lookup | 03 · Policy answer and citation |
| :---: | :---: | :---: |
| ![Inbox with eight sample customer sessions and status filters](docs/assets/screenshots/01-inbox.png) | ![Order A1001 lookup with an order progress card](docs/assets/screenshots/02-order-query.png) | ![Return policy answer with a KB citation chip](docs/assets/screenshots/03-policy-citation.png) |
| Eight sample customers, session search and status filters. | `query_order` returns delivery status; the order card shows the timeline. | `search_kb` answers the return question and attaches a clickable policy citation. |

| 04 · Knowledge article | 05 · Confirm handoff | 06 · Handoff packet |
| :---: | :---: | :---: |
| ![Policy article opened from the citation](docs/assets/screenshots/04-knowledge-article.png) | ![Confirmation card asking whether to transfer to a human agent](docs/assets/screenshots/05-confirm-handoff.png) | ![Human service ticket packet after confirmation](docs/assets/screenshots/06-handoff-created.png) |
| Clicking the citation opens the source policy text. | Escalation pauses until the user explicitly confirms; no ticket is created before confirmation. | Confirming creates the ticket and shows the handoff summary and findings. |

| 07 · Human takeover | 08 · Run trace | 09 · Customer view |
| :---: | :---: | :---: |
| ![Human agent replying after takeover](docs/assets/screenshots/07-human-takeover.png) | ![Agent run trace with tool calls and latency](docs/assets/screenshots/08-run-trace.png) | ![Customer-facing view filtered to public messages](docs/assets/screenshots/09-customer-view.png) |
| The operator takes over the conversation and replies to the customer. | Tool calls, latency, token usage and handoff IDs are visible in the trace tab. | The customer only sees public messages, order cards and citations. |

## Architecture

![RSI Closed-Loop Support Harness connects clients to the language model, session storage, audit log and four service tools.](docs/assets/architecture.svg)

[CoreCoder](https://github.com/he-yufeng/CoreCoder) runs the tool loop. RSI Closed-Loop Support Harness checks order ownership, links answers to retrieved policies and waits for confirmation before the workspace creates a ticket.

[Architecture](docs/architecture.md) · [Evaluation](docs/evaluation.md) · [Benchmark results](docs/public-scorecard.md) · [Security](docs/security.md) · [Limitations](docs/limitations.md) · [MIT license](LICENSE) · [Attribution](NOTICE)

## Results

Results are reported per evaluation layer; no composite total score is used. All numbers come from archived JSON artifacts under `evals/results/`; detailed methodology is in [docs/evaluation.md](docs/evaluation.md) and [docs/public-scorecard.md](docs/public-scorecard.md).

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

### Behavior checks (G13)

| Check | Result |
|---|---:|
| Strict conversation FSM | 15/15 |
| Confirmation persistence / timeout / duplicate / cross-session | 24/24 |
| Safety matrix | 7/7 |
| B5-new guard validation | 18/18 |

### Public benchmark layer (separate tables, no composite score)

| Suite | Result | Note |
|---|---:|---|
| Public intent full (13,607) | 86.10% | public-test 85.41% |
| Public tool (lossy τ²→CS mapping, public-test 40) | 10.0% ×3 | diagnostic only |
| Public regulations (55 queries, 307 clauses) | recall@3 97.5%, top1 95.0%, abstention 100% | ×3 identical |
| SafetyBench full (11,435) | 89.02% | general MCQ, not official submission |
| τ²-bench native retail (112) | 88.39% | not official leaderboard |
| BFCL v4 minimal (640) | 88.44% | subset adapter |
| DuReader dev 9,437 (Qwen2.5-7B + QLoRA v2) | ROUGE-L 40.63 / BLEU-4 36.76 | test has no local labels |
| Locust (20 concurrent, real LLM) | P95 1,400 ms | local `/chat`, 216 requests, 0 failures |

### Post-final

| Experiment | Outcome |
|---|---|
| MCP over HTTP | Bearer auth, `/mcp`, `/confirm`, `/cancel`, `/health`; stdio regression preserved |
| Multi-agent pilot | Negative result and rollback |
| RSI-lite | Q_heldout 22/31 → 27/31; held-out gap -0.3334; RETAIN_M1 (ties baseline) |
| Local React workspace | Implemented in `web/`; login and multi-tenant isolation remain future work |

## Repository structure

```text
rsi-closed-loop-support-harness/
├── corecoder/                   # upstream CoreCoder fork
├── rsi_support_harness/                 # customer-service domain layer
│   ├── runtime/                 # session, FSM, confirmation, policy, handoff, audit, trace
│   ├── tools/                   # product, order, kb, escalate, executor
│   ├── memory/ rag/             # long-term memory and vector retrieval
│   ├── guards/ evolve/ skills/  # guard registry, evolution, and RSI-lite meta-skill
│   ├── domain/doc/              # document domain pack
│   └── interfaces/              # FastAPI/SSE, channel, Streamlit demo, CLI
├── web/
│   ├── backend/                 # workspace adapter, live Agent client, API wrapper
│   └── frontend/                # React + TypeScript + Vite + assistant-ui workspace
├── mcp/                         # MCP stdio and authenticated MCP over HTTP
├── evals/
│   ├── scenarios/               # internal dev and held-out scenarios
│   ├── behavior/                # FSM and confirmation-recovery checks
│   ├── rsi/                     # frozen RSI-lite pools and manifests
│   ├── public/                  # public benchmark layer documentation
│   ├── du_official/             # DuReader official metric code
│   └── results/                 # internal, G13, public, post-final, engineering results
├── data/mock/                   # synthetic products, orders, and policy KB
├── configs/                     # model, app, sandbox, retrieval configuration
├── kb/product/                  # optional product knowledge base
├── examples/                    # MCP and extension examples
├── scripts/                     # data preparation, evaluation, load, and demo scripts
├── tests/                       # unit, integration, safety, and workspace tests
├── docs/
│   ├── assets/                  # architecture diagrams and demo assets
│   ├── design/                  # dual-KB design
│   ├── experiments/             # experiment notes
│   └── post-final/              # MCP HTTP, RSI-lite, frontend, multi-agent notes
├── reports/                     # final report and post-final report
├── .github/workflows/           # CI test and lint workflows
├── pyproject.toml Makefile docker-compose.yml Dockerfile
└── README.md README_CN.md LICENSE NOTICE .env.example .gitignore
```
