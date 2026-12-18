<h1 align="center"><img src="docs/assets/mark.svg" width="36" height="36" align="absmiddle" alt=""> SupportLoop</h1>

<p align="center">客服 Agent 可以查询订单、引用售后政策，并在用户确认后将会话转交给人工客服。</p>

<p align="center">
  <a href="https://supportloop-demo.arthur12137.chatgpt.site/"><strong>立即在线体验</strong></a> &nbsp;·&nbsp;
  <a href="web/frontend/README.md">本地 Agent 配置</a> &nbsp;·&nbsp;
  <a href="docs/assets/SupportLoop-Demo.zip?raw=true">下载离线演示</a> &nbsp;·&nbsp;
  <a href="README.md">English</a>
</p>

[![点击体验 SupportLoop 客服工作台，查看示例订单和退货政策](docs/assets/workspace.png)](https://supportloop-demo.arthur12137.chatgpt.site/)

## 快速体验

点击「立即在线体验」或上方截图，无需登录或安装。

- **查订单**　选择林小满的会话，输入「A1001 到哪了？」，点开订单卡和政策引用查看详情。
- **转人工**　依次点击「申请退款」「确认转人工」「接手会话」。发送客服回复后，切换到「客户视角」查看效果。

公开版使用示例数据和模拟回复。对话只保存在当前标签页，分享链接不会带上聊天记录。连接真实模型的 [Agent 工作台](web/frontend/README.md) 保持私有。

## 系统架构

![工作台等客户端通过 SupportLoop 会话接入模型、存储与审计，并调用订单、商品、知识库和转人工工具。](docs/assets/architecture-zh.svg)

[CoreCoder](https://github.com/he-yufeng/CoreCoder) 驱动工具调用。SupportLoop 校验订单归属、核对政策引用，并在用户确认后创建工单。

[架构详解](docs/architecture.md) · [评测方法](docs/evaluation.md) · [评测结果](docs/public-scorecard.md) · [安全机制](docs/security.md) · [已知限制](docs/limitations.md) · [MIT 许可](LICENSE) · [项目来源](NOTICE)
