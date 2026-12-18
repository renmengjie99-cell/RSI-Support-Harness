import { createRoot } from 'react-dom/client'
import App from './App'
import { bootstrap } from './model'
const root = createRoot(document.getElementById('root')!)
root.render(<div className="welcome">正在连接 RSI Closed-Loop Support Harness…</div>)
bootstrap()
  .then(() => root.render(<App />))
  .catch(() =>
    root.render(
      <section className="welcome">
        <h2>无法连接本机 RSI Closed-Loop Support Harness</h2>
        <p>请启动后端，从 http://127.0.0.1:8197 打开工作台。</p>
        <button className="soft" onClick={() => location.reload()}>
          重新连接
        </button>
      </section>,
    ),
  )
