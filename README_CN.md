<h1 align="center"><img src="docs/assets/mark.svg" width="36" height="36" align="absmiddle" alt=""> SupportLoop</h1>

<p align="center">客服 Agent 可以查询订单、引用售后政策，并在用户确认后将会话转交给人工客服。</p>

<p align="center">
  <a href="http://127.0.0.1:8197/"><strong>打开本地工作台 ↗</strong></a> &nbsp;·&nbsp;
  <a href="web/frontend/README.md">启动指南</a> &nbsp;·&nbsp;
  <a href="docs/assets/SupportLoop-Demo.zip?raw=true">下载离线演示</a> &nbsp;·&nbsp;
  <a href="README.md">English</a>
</p>

[![点击打开本地 SupportLoop 工作台，查看物流时间线和退货政策引用](docs/assets/workspace.png)](http://127.0.0.1:8197/)

## 快速体验

- **连接真实模型**　[启动本地服务](web/frontend/README.md)后，点击上方截图。在林小满的会话里问「A1001 到哪了？」，打开「运行记录」查看实际调用的工具。
- **离线体验**　解压离线演示包，用浏览器打开 `SupportLoop-Demo.html`。依次点击「申请退款」「确认转人工」「接手会话」，体验模拟转接。

两个版本都使用示例订单。本地工作台确认转接后会创建测试工单，不会实际退款或联系外部客服。

## 系统架构

![工作台等客户端通过 SupportLoop 会话接入模型、存储与审计，并调用订单、商品、知识库和转人工工具。](docs/assets/architecture-zh.svg)

[CoreCoder](https://github.com/he-yufeng/CoreCoder) 驱动工具调用。SupportLoop 校验订单归属、核对政策引用，并在用户确认后创建工单。

[架构详解](docs/architecture.md) · [评测方法](docs/evaluation.md) · [评测结果](docs/public-scorecard.md) · [安全机制](docs/security.md) · [已知限制](docs/limitations.md) · [MIT 许可](LICENSE) · [项目来源](NOTICE)
