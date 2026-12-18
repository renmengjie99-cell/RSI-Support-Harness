<h1 align="center"><img src="docs/assets/mark.svg" width="36" height="36" align="absmiddle" alt=""> SupportLoop</h1>

<p align="center">A customer service agent for order tracking, policy questions and human handoff.</p>

<p align="center">
  <a href="http://127.0.0.1:8197/"><strong>Open local workspace ↗</strong></a> &nbsp;·&nbsp;
  <a href="web/README.md">Setup</a> &nbsp;·&nbsp;
  <a href="docs/assets/SupportLoop-Demo.zip?raw=true">Download offline demo</a> &nbsp;·&nbsp;
  <a href="README_CN.md">简体中文</a>
</p>

[![Open the local SupportLoop workspace showing an order timeline and a cited return policy](docs/assets/workspace.png)](http://127.0.0.1:8197/)

## Try it

- **With a model** — [Start the local service](web/README.md#local-setup), then click the screenshot. Open 林小满’s conversation and ask `A1001 到哪了？`. Select **运行记录** to see which tools ran.
- **Without a server** — Unzip the offline demo and open `SupportLoop-Demo.html` in a browser. Try a simulated handoff by selecting **申请退款** (request a refund), **确认转人工** (confirm) and **接手会话** (take over).

Both versions use sample orders. Confirming a handoff in the local workspace creates a test ticket. No payment or external help desk is connected.

## Architecture

![SupportLoop connects clients to the language model, session storage, audit log and four service tools.](docs/assets/architecture.svg)

[CoreCoder](https://github.com/he-yufeng/CoreCoder) runs the tool loop. SupportLoop checks order ownership, links answers to retrieved policies and waits for confirmation before the workspace creates a ticket.

[Architecture](docs/architecture.md) · [Evaluation](docs/evaluation.md) · [Benchmark results](docs/public-scorecard.md) · [Security](docs/security.md) · [Limitations](docs/limitations.md) · [MIT license](LICENSE) · [Attribution](NOTICE)
