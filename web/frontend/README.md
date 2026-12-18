# RSI Closed-Loop Support Harness 客服工作台

[在线体验客服工作台](https://supportloop-demo.arthur12137.chatgpt.site/)，无需安装。公开版使用示例数据和模拟回复，以下配置仅用于私有 Agent 联调。

使用 React、TypeScript、Vite 和 assistant-ui 实现。请先按[工作台说明](../README.md)配置模型，并在仓库根目录运行下列命令。

```sh
python -m pip install -e .
pnpm --dir web/frontend install --frozen-lockfile
pnpm --dir web/frontend build
python -m uvicorn web.backend.workspace:app --host 127.0.0.1 --port 8197
```

访问 [本机工作台](http://127.0.0.1:8197/)。开发时另开终端运行 `pnpm --dir web/frontend dev`，在 [Vite 页面](http://127.0.0.1:5187/) 查看修改。模型地址和密钥仅在 Python 后端配置。

- `src/App.tsx` 渲染收件箱、客户资料、知识库、运行记录和交接摘要。
- `src/Thread.tsx` 通过 assistant-ui 渲染消息、工具卡片和输入框。
- `src/model.ts` 处理工作台数据和 SSE 事件。
- `src/workspace.ts` 管理会话状态、转接确认、坐席操作与刷新。

使用林小满的会话测试 A1001 物流和拆封退货政策，再点击「申请退款」确认转人工。接手后可分别发送客户消息、客服回复和内部备注。客户视角仅供本机预览。确认会写入本地测试工单，不会实际退款。
