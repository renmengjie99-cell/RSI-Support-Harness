<h1 align="center"><img src="docs/assets/mark.svg" width="36" height="36" align="absmiddle" alt=""> SupportLoop</h1>

<p align="center">A customer service agent for order tracking, policy questions and human handoff.</p>

<p align="center">
  <a href="https://supportloop-demo.arthur12137.chatgpt.site/"><strong>Try the online demo</strong></a> &nbsp;·&nbsp;
  <a href="web/README.md">Local Agent setup</a> &nbsp;·&nbsp;
  <a href="docs/assets/SupportLoop-Demo.zip?raw=true">Download offline demo</a> &nbsp;·&nbsp;
  <a href="README_CN.md">简体中文</a>
</p>

[![Try the SupportLoop demo with sample orders and policies](docs/assets/workspace.png)](https://supportloop-demo.arthur12137.chatgpt.site/)

## Try it

Open the demo or click the screenshot. No sign-in or installation is required.

- **Track an order** — Select 林小满 and ask `A1001 到哪了？`. Click the order card or a policy citation to inspect the details.
- **Try a handoff** — Select **申请退款** (request a refund), **确认转人工** (confirm) and **接手会话** (take over). Switch to **客户视角** to see the customer's view.

The public demo uses sample data and simulated replies. Sharing the link leaves your conversation in your own tab. The [real Agent](web/README.md) runs separately and stays private.

## Architecture

![SupportLoop connects clients to the language model, session storage, audit log and four service tools.](docs/assets/architecture.svg)

[CoreCoder](https://github.com/he-yufeng/CoreCoder) runs the tool loop. SupportLoop checks order ownership, links answers to retrieved policies and waits for confirmation before the workspace creates a ticket.

[Architecture](docs/architecture.md) · [Evaluation](docs/evaluation.md) · [Benchmark results](docs/public-scorecard.md) · [Security](docs/security.md) · [Limitations](docs/limitations.md) · [MIT license](LICENSE) · [Attribution](NOTICE)
