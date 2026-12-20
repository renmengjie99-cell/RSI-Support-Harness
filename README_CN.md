<h1 align="center"><img src="docs/assets/mark.svg" width="36" height="36" align="absmiddle" alt=""> RSI Closed-Loop Support Harness</h1>

<p align="center">客服 Agent 可以查询订单、引用售后政策，并在用户确认后将会话转交给人工客服。</p>

<p align="center">
  <a href="https://supportloop-demo.arthur12137.chatgpt.site/"><strong>立即在线体验</strong></a> &nbsp;·&nbsp;
  <a href="web/frontend/README.md">本地 Agent 配置</a> &nbsp;·&nbsp;
  <a href="docs/assets/RSI-CLSH-Demo.zip?raw=true">下载离线演示</a> &nbsp;·&nbsp;
  <a href="README.md">English</a>
</p>

[![点击体验 RSI Closed-Loop Support Harness 客服工作台，查看示例订单和退货政策](docs/assets/workspace.png)](https://supportloop-demo.arthur12137.chatgpt.site/)

## 快速体验

点击「立即在线体验」或上方截图，无需登录或安装。

- **查订单**　选择林小满的会话，输入「A1001 到哪了？」，点开订单卡和政策引用查看详情。
- **转人工**　依次点击「申请退款」「确认转人工」「接手会话」。发送客服回复后，切换到「客户视角」查看效果。

公开版使用示例数据和模拟回复。对话只保存在当前标签页，分享链接不会带上聊天记录。连接真实模型的 [Agent 工作台](web/frontend/README.md) 在本机运行，需要自己配置模型服务。

## 演示视频

[![观看 40 秒 RSI Closed-Loop Support Harness 真实模型演示](docs/assets/demo-poster.jpg)](https://renmengjie99-cell.github.io/RSI-closed-loop-support-harness/)

▶ **真实模型实录**（40 秒，1440×900）：订单查询 → 政策引用 → 知识库原文 → 退款确认 → 人工服务单 → 人工接手 → 运行记录 → 客户视角。录制使用 `deepseek-flash`，模型等待时间按 1× 速度保留。

- [在线播放页（GitHub Pages）](https://renmengjie99-cell.github.io/RSI-closed-loop-support-harness/)
- [MP4 视频](docs/assets/demo.mp4)
- [GIF 预览](docs/assets/demo.gif)
- [视频封面](docs/assets/demo-poster.jpg)

## 界面截图

| 01 · 收件箱 | 02 · 订单查询 | 03 · 政策回答与引用 |
| :---: | :---: | :---: |
| ![包含 8 个示例客户会话和状态筛选的收件箱](docs/assets/screenshots/01-inbox.png) | ![查询订单 A1001 并显示订单进度卡](docs/assets/screenshots/02-order-query.png) | ![带 KB 引用标签的退货政策回答](docs/assets/screenshots/03-policy-citation.png) |
| 展示 8 个示例客户、会话搜索和状态筛选。 | `query_order` 返回物流状态，订单卡片展示下单、发货、签收进度。 | `search_kb` 回答退换货政策，并附带可点击的引用标签。 |

| 04 · 知识库原文 | 05 · 确认转人工 | 06 · 人工服务单 |
| :---: | :---: | :---: |
| ![从引用打开的政策原文](docs/assets/screenshots/04-knowledge-article.png) | ![询问是否转交人工客服的确认卡片](docs/assets/screenshots/05-confirm-handoff.png) | ![确认后生成的人工服务单和交接摘要](docs/assets/screenshots/06-handoff-created.png) |
| 点击引用会打开对应的政策原文。 | 转人工会暂停在确认卡片，用户确认前不会创建工单。 | 确认后创建工单，并展示交接摘要、发现和关联订单。 |

| 07 · 人工接手 | 08 · 运行记录 | 09 · 客户视角 |
| :---: | :---: | :---: |
| ![人工客服接手并回复客户](docs/assets/screenshots/07-human-takeover.png) | ![包含工具调用和延迟的 Agent 运行记录](docs/assets/screenshots/08-run-trace.png) | ![只显示公开消息和卡片的客户视角](docs/assets/screenshots/09-customer-view.png) |
| 人工客服接手会话并回复客户。 | 运行记录展示工具调用、延迟、token 用量和交接 ID。 | 客户视角只显示公开消息、订单卡片和引用。 |

## 全局架构图

![RSI Closed-Loop Support Harness 全局架构图：前端客服工作台、后端主 Agent 会话编排与受控运行时、模型 / 记忆 / 知识 / 自进化，以及底部八步前后端交互时序](docs/assets/global-architecture.png)

> 高清原图：[PNG](docs/assets/global-architecture.png) · [可编辑 SVG](docs/assets/global-architecture.svg)（2560×1600）。图中以“前端工作台、后端会话编排、主 Agent 工具循环、短期上下文、长期记忆、RAG 双知识库、确认门、人工交接、护栏 / RSI-lite 自进化”等能力名词展示；底部 8 步归纳从客户消息到可审计闭环的前后端交互，不依赖具体实现文件名。完整说明见 [架构详解](docs/architecture.md)。

## 系统架构

![工作台等客户端通过 RSI Closed-Loop Support Harness 会话接入模型、存储与审计，并调用订单、商品、知识库和转人工工具。](docs/assets/architecture-zh.svg)

[CoreCoder](https://github.com/he-yufeng/CoreCoder) 驱动工具调用。RSI Closed-Loop Support Harness 校验订单归属、核对政策引用，并在用户确认后创建工单。

[架构详解](docs/architecture.md) · [评测方法](docs/evaluation.md) · [评测结果](docs/public-scorecard.md) · [安全机制](docs/security.md) · [已知限制](docs/limitations.md) · [MIT 许可](LICENSE) · [项目来源](NOTICE)

## 评测结果

评测按层分别汇报，不合成总分。所有数字来自 `evals/results/` 下归档的 JSON 产物；评测方法和完整口径见 [docs/evaluation.md](docs/evaluation.md) 与 [docs/public-scorecard.md](docs/public-scorecard.md)。

### 内部评测（合成场景，业务验收）

| 项目 | 结果 |
|---|---:|
| B4 dev / held-out | 39/40 = 97.5% / 19/20 = 95.0% |
| B5-new dev / guard-val / final-heldout | 40/40 / 18/18 / 19/20 |
| 内部 held-out ×3 | 20/20 ×3 |
| RAG recall@3 dev / held-out | 100% / 100% |
| 记忆 | 10/10；leak=0、stale=0 |
| 文档 domain pack | 10/10 |
| 引用 / 拒答最终审计 | 37/37 = 100% / 15/15 = 100% |

### 行为评测（G13）

| 检查项 | 结果 |
|---|---:|
| 严格对话 FSM | 15/15 |
| 确认持久化 / 超时 / 重复 / 跨会话 | 24/24 |
| 安全矩阵 | 7/7 |
| B5-new 护栏验证 | 18/18 |

### 公开题库层（分表记录，不合成总分）

| 套件 | 结果 | 说明 |
|---|---:|---|
| Public intent full（13,607） | 86.10% | public-test 85.41% |
| Public tool（lossy τ²→CS 映射，public-test 40） | 10.0% ×3 | 仅作诊断 |
| Public regulations（55 query，307 条款） | recall@3 97.5%、top1 95.0%、abstention 100% | 三次一致 |
| SafetyBench full（11,435） | 89.02% | 通用选择题，非官方提交 |
| τ²-bench native retail（112） | 88.39% | 非官方榜单成绩 |
| BFCL v4 minimal（640） | 88.44% | 子集 adapter |
| DuReader dev 9,437（Qwen2.5-7B + QLoRA v2） | ROUGE-L 40.63 / BLEU-4 36.76 | test 无本地标注 |
| Locust（20 并发，真实 LLM） | P95 1,400 ms | 本地 `/chat`，216 请求，0 失败 |

### Post-final 实验

| 实验 | 结论 |
|---|---|
| MCP over HTTP | 已实现 Bearer 鉴权、`/mcp`、`/confirm`、`/cancel`、`/health`；保留 stdio 回归 |
| 多 Agent 试点 | 负结果，已回滚 |
| RSI-lite | Q_heldout 22/31 → 27/31；held-out gap -0.3334；RETAIN_M1（追平基线） |
| 本地 React 工作台 | 已在 `web/` 实现；登录和多租户隔离仍属后续工作 |

## 项目结构

```text
rsi-closed-loop-support-harness/
├── corecoder/                   # 上游 CoreCoder fork
├── rsi_support_harness/                 # 客服 Agent 领域层
│   ├── runtime/                 # 会话、FSM、确认、策略、Handoff、审计、trace
│   ├── tools/                   # 商品、订单、知识库、转人工工具和执行器
│   ├── memory/ rag/             # 长期记忆与向量检索
│   ├── guards/ evolve/ skills/  # 护栏注册、演化与 RSI-lite meta-skill
│   ├── domain/doc/              # 文档 domain pack
│   └── interfaces/              # FastAPI/SSE、Channel、Streamlit demo、CLI
├── web/
│   ├── backend/                 # 工作台适配器、真实 Agent 客户端、API 包装层
│   └── frontend/                # React + TypeScript + Vite + assistant-ui 工作台
├── mcp/                         # MCP stdio 与带鉴权的 MCP over HTTP
├── evals/
│   ├── scenarios/               # 内部 dev 与 held-out 场景
│   ├── behavior/                # FSM 与确认恢复评测
│   ├── rsi/                     # RSI-lite 冻结池与清单
│   ├── public/                  # 公开题库层说明
│   ├── du_official/             # DuReader 官方指标代码
│   └── results/                 # internal、G13、public、post-final、engineering 结果
├── data/mock/                   # 合成商品、订单与政策知识库
├── configs/                     # 模型、应用、沙箱、检索配置
├── kb/product/                  # 可选商品知识库
├── examples/                    # MCP 与扩展示例
├── scripts/                     # 数据构建、评测、压测与 demo 脚本
├── tests/                       # 单元、集成、安全与工作台测试
├── docs/
│   ├── assets/                  # 架构图与演示素材
│   ├── design/                  # 双知识库设计
│   ├── experiments/             # 实验记录
│   └── post-final/              # MCP HTTP、RSI-lite、前端、多 Agent 记录
├── reports/                     # 最终报告与 post-final 报告
├── .github/workflows/           # CI 测试与 lint 工作流
├── pyproject.toml Makefile docker-compose.yml Dockerfile
└── README.md README_CN.md LICENSE NOTICE .env.example .gitignore
```
