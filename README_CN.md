# SupportLoop

**SupportLoop** 是一个基于 [CoreCoder](https://github.com/he-yufeng/CoreCoder) Agent Harness 构建的客服 Agent 运行时。它保留 CoreCoder 的主循环、工具协议、权限、上下文和 trace，并增加客服领域层：带引用的 RAG、跨会话记忆、显式对话 FSM、人工转接（Handoff）、工具治理、可审计的护栏演化、MCP、Skill 与 FastAPI/SSE 接口。

> 工程学习项目 / 可复现实验框架，不是生产系统。所有数字来自本地 JSON 结果，按评测层分别汇报，不合成总分。

## 核心能力

- **Agent 运行时**：CoreCoder 主循环 + `supportloop` 领域层。
- **证据优先的 RAG**：政策/商品知识检索，支持 `[KB#...]`、`[P#...]` 引用、向量/关键词检索和双知识库。
- **长期记忆**：跨会话事实、来源记录、防泄漏/防过期、客户隔离。
- **受控流程**：严格 FSM、持久化确认、幂等、会话锁、HandoffPacket。
- **治理**：权限分级、审计日志、沙箱策略、工具 `side_effect/read_only/timeout_s` 元数据与执行器并发规则。
- **护栏演化**：taxonomy → mine → propose → shadow → gate → ledger → active，并保护 held-out。
- **接口**：FastAPI `/chat` 与 `/chat/stream` SSE、Streamlit 单页 demo、MCP stdio 与 MCP over HTTP。
- **Post-final 实验**：RSI-lite meta-skill 优化；多 Agent 试点记录为负结果并回滚。

## 主要结果

| 层级 | 结果 |
|---|---:|
| B4 dev / held-out | 39/40 = 97.5% / 19/20 = 95.0% |
| B5-new dev / guard-val / final-heldout | 40/40 / 18/18 / 19/20 |
| 内部 held-out ×3 | 20/20 ×3 |
| RAG recall@3 dev / held-out | 100% / 100% |
| 记忆 | 10/10；leak=0、stale=0 |
| 文档 domain pack | 10/10 |
| G13 FSM / 确认持久化 / 安全矩阵 | 15/15 / 24/24 / 7/7 |
| 引用 / 拒答最终审计 | 37/37 / 15/15 |
| Public intent full | 86.10%（public-test 85.41%） |
| Public regulations | recall@3 97.5%、top1 95.0%、abstention 100% |
| SafetyBench full | 89.02% |
| τ² native retail | 88.39% |
| BFCL minimal | 88.44% |
| DuReader dev（Qwen2.5-7B QLoRA v2） | ROUGE-L 40.63 / BLEU-4 36.76 |
| Locust（20 并发真实 LLM） | P95 1,400ms，0 失败 |
| MCP over HTTP | 已实现：Bearer 鉴权、`/mcp`、`/confirm`、`/cancel`、`/health` |
| 多 Agent 试点 | 负结果回滚 |
| RSI-lite | Q_heldout 22/31 → 27/31，gap -0.3334，RETAIN_M1（追平基线） |
| 客服前端 | [本地 React 工作台](web/frontend/README.md)支持订单查询、知识引用和人工转接，尚未接入生产鉴权与租户隔离 |

## 快速开始

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -e ".[dev,evals]"
cp .env.example .env
python scripts/demo.py
```

启动 API：

```bash
uvicorn supportloop.interfaces.api:app --host 127.0.0.1 --port 8000
```

启动 MCP over HTTP（需要 `MCP_HTTP_TOKEN`）：

```bash
set MCP_HTTP_TOKEN=change-me
python -m mcp.http_server
```

运行测试：

```bash
pytest -q tests
python -m compileall -q corecoder supportloop mcp
```

## 目录

```text
supportloop-agent/
├── corecoder/                  # 上游 CoreCoder fork
├── supportloop/                # 客服领域层
│   ├── runtime/ tools/ memory/ rag/
│   ├── guards/ evolve/ skills/
│   ├── domain/                 # 文档 domain pack
│   └── interfaces/             # FastAPI/SSE、Channel、Streamlit、CLI
├── mcp/                        # stdio + HTTP MCP
├── web/                        # React 客服工作台与本地 FastAPI 接口
├── evals/                      # 场景、行为评测、RSI、公开数据套件、结果
├── data/mock/                  # 合成 mock 数据
├── configs/ kb/ scripts/ tests/
├── docs/                       # 架构、评测、实验、post-final 文档
├── reports/                    # 最终报告
├── .github/
├── pyproject.toml Makefile docker-compose.yml
└── README.md LICENSE NOTICE .env.example .gitignore
```

## 文档

- [架构](docs/architecture.md)
- [评测](docs/evaluation.md)
- [公开评分表](docs/public-scorecard.md)
- [安全与治理](docs/security.md)
- [局限](docs/limitations.md)
- [路线图](docs/roadmap.md)
- [实验记录](docs/experiments/)
- [Post-final 记录](docs/post-final/)
- [最终报告](reports/final_report.md)

## 来源与许可

SupportLoop 是基于 CoreCoder（MIT）的 fork。详见 `NOTICE` 和 `LICENSE`。
