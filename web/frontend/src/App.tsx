import { useState, useMemo, useRef, useEffect } from 'react'
import {
  Inbox,
  BookOpen,
  Users,
  Settings2,
  CircleHelp,
  Search,
  PanelRight,
  PanelRightClose,
  Check,
  ChevronDown,
  ChevronRight,
  ChevronLeft,
  Radio,
  Globe,
  Copy,
  Sparkles,
  Headset,
  Tag,
  Activity,
  Monitor,
  NotebookPen,
  X,
  UserRound,
  RotateCcw,
  CheckCheck,
  ArrowUpRight,
  FileText,
  ArrowLeft,
  UserRoundCheck,
  RefreshCw,
  SquarePen,
  ShoppingBag,
  Moon,
  Sun,
} from 'lucide-react'
import Thread from './Thread'
import { Space, useSpace, useWorkspace } from './workspace'
import { call, Chat, states, docs, productBy, orderBy, docBy, modelName } from './model'
import { Avatar, Mark, ProductArt } from './Art'
import './style.css'
function Header() {
  const s = useSpace()
  return (
    <header className="top">
      <div className="brand">
        <Mark size={32} />
        <b>RSI Closed-Loop Support Harness</b>
        <span className="breadcrumb">客服工作台</span>
      </div>
      <div className="top-actions">
        <button
          className={s.online ? 'local' : 'local off'}
          onClick={() => s.open('settings')}
          title="查看联调设置"
        >
          <i />
          {s.online ? modelName.replace(/-Instruct$/, '').replace(/-(\d+B)$/, ' · $1') : '模型未连接'}
          <ChevronDown size={14} />
        </button>
        <button
          className="soft preview"
          onClick={() => {
            s.client(true)
            s.setList(false)
          }}
        >
          <Monitor size={16} />
          客户视角
        </button>
        <button className="profile" aria-label="工作台设置" onClick={() => s.open('settings')}>
          <Avatar n={8} size={30} />
          <i />
        </button>
      </div>
    </header>
  )
}
function Rail() {
  const s = useSpace()
  return (
    <nav className="rail">
      <button className="nav-current" onClick={() => s.setList(true)} title="收件箱">
        <Inbox />
      </button>
      <button title="客户列表" onClick={() => s.open('people')}>
        <Users />
      </button>
      <button title="知识库" onClick={() => s.open('library')}>
        <BookOpen />
      </button>
      <span />
      <button onClick={() => s.setDark(!s.dark)} title={s.dark ? '浅色模式' : '深色模式'}>
        {s.dark ? <Sun /> : <Moon />}
      </button>
      <button title="联调指南" onClick={() => s.open('help')}>
        <CircleHelp />
      </button>
      <button title="设置" onClick={() => s.open('settings')}>
        <Settings2 />
      </button>
    </nav>
  )
}
function List() {
  const s = useSpace(),
    [query, search] = useState(''),
    [filter, change] = useState(0)
  const input = useRef<HTMLInputElement>(null)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k' && !s.modal && !s.view) {
        e.preventDefault()
        s.setList(true)
        requestAnimationFrame(() => input.current?.focus())
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [s.modal, s.view])
  useEffect(() => {
    change(0)
    search('')
  }, [s.c.id])
  const groups = [
    s.chats,
    s.chats.filter((x) => x.state === 'queue'),
    s.chats.filter((x) => x.state === 'done'),
  ]
  const rows = groups[filter].filter((x) =>
    [x.name, x.customer, x.order, x.subject, ...x.messages.map((m) => m.text)]
      .join(' ')
      .toLowerCase()
      .includes(query.trim().toLowerCase()),
  )
  return (
    <aside className="inbox">
      <div className="inbox-head">
        <h2>收件箱</h2>
        <button className="icon" onClick={() => s.open('new')} title="新建会话">
          <SquarePen size={18} />
        </button>
      </div>
      <label className="search">
        <Search size={15} />
        <input
          ref={input}
          placeholder="搜索会话"
          value={query}
          onChange={(e) => search(e.target.value)}
        />
        {query ? (
          <button onClick={() => search('')}>
            <X size={14} />
          </button>
        ) : (
          <kbd>Ctrl K</kbd>
        )}
      </label>
      <div className="filter">
        {['全部', '待接手', '已解决'].map((t, i) => (
          <button key={t} onClick={() => change(i)} className={filter === i ? 'active' : ''}>
            {t}
            {i !== 2 && <small>{groups[i].length}</small>}
          </button>
        ))}
      </div>
      <div className="rows">
        {rows.map((x) => {
          const last = x.messages.filter((m) => !['note', 'event'].includes(m.role) && m.text).at(-1)
          const text = x.state === 'queue' ? x.messages.find((m) => m.role === 'user')?.text : last?.text
          return (
            <button
              key={x.id}
              className={'row' + (s.c.id === x.id ? ' selected' : '')}
              onClick={() => s.jump(x)}
            >
              <span className="pic">
                <Avatar n={x.face} size={36} />
                {x.unread && <i />}
              </span>
              <span className="summary">
                <span className="rowname">
                  {x.name}
                  <small>{last?.time || x.customer}</small>
                </span>
                <span className="snippet">
                  {x.state === 'done' && <CheckCheck size={14} />}
                  {x.state === 'queue' && <i className="attention" />}
                  <span>{text || x.order + ' · ' + productBy(orderBy(x.order).items[0].sku).name}</span>
                </span>
              </span>
            </button>
          )
        })}
        {!rows.length && <p className="empty">暂无匹配会话</p>}
      </div>
      <div className="mobile-actions">
        <button onClick={() => s.open('people')}>
          <Users size={14} />
          客户
        </button>
        <button onClick={() => s.open('library')}>
          <BookOpen size={14} />
          知识库
        </button>
        <button onClick={() => s.open('settings')}>
          <Settings2 size={14} />
          设置
        </button>
      </div>
    </aside>
  )
}
function Status({ c }: { c: Chat }) {
  return (
    <span className={'badge ' + c.state}>
      <i />
      {states[c.state]}
    </span>
  )
}
function MainHead() {
  const s = useSpace()
  return (
    <div className="main-head">
      <div className="flex">
        <button className="icon mobile-back" title="会话列表" onClick={() => s.setList(true)}>
          <ChevronLeft size={21} />
        </button>
        <h2>{s.c.name}</h2>
        <Status c={s.c} />
      </div>
      <div className="flex">
        <button
          className="soft resolve"
          title={s.closed ? '重新打开' : '标记解决'}
          disabled={s.busy || s.pending}
          onClick={() => s.transition(s.closed ? 'resume' : 'done')}
        >
          {s.closed ? <RotateCcw size={15} /> : <Check size={16} />}
          <span>{s.closed ? '重新打开' : '标记解决'}</span>
        </button>
        <button
          className="icon"
          title={s.showDetails ? '收起详情' : '会话详情'}
          onClick={() => s.details(!s.showDetails)}
        >
          {s.showDetails ? <PanelRightClose size={18} /> : <PanelRight size={18} />}
        </button>
      </div>
    </div>
  )
}
function Details() {
  const s = useSpace(),
    { c, order } = s,
    pkt = c.packet
  const refList = [...new Set(c.messages.flatMap((x) => (x.ref ? [x.ref] : [])))]
  const articles = refList.map((id) => docBy(id)).filter((x) => !!x)
  return (
    <aside className="details">
      <div className="dtabs">
        <button onClick={() => s.setTab(0)} className={!s.tab ? 'active' : ''}>
          会话详情
        </button>
        <button className={s.tab ? 'active' : ''} onClick={() => s.setTab(1)}>
          运行记录
        </button>
        <button className="icon dismiss" onClick={() => s.details(false)} title="关闭详情">
          <X size={16} />
        </button>
      </div>
      <div className="info">
        {s.tab === 0 ? (
          <>
            <section>
              <div className="person">
                <Avatar n={c.face} size={46} />
                <div>
                  <b>{c.name}</b>
                  <button onClick={() => s.copy(c.customer)} title="复制客户编号">
                    {c.customer} <Copy size={12} />
                  </button>
                </div>
              </div>
              <div className="line">
                <span>
                  <Globe />
                  来源渠道
                </span>
                <b>网页客服</b>
              </div>
              <div className="line">
                <span>
                  <UserRoundCheck />
                  接待方
                </span>
                <b>
                  {s.queued ? '待分配' : s.human ? '客服小周' : s.closed ? '已结束' : 'RSI Closed-Loop AI'}
                </b>
              </div>
              <div className="line">
                <span>
                  <Tag />
                  会话标签
                </span>
                <div className="tags">
                  {c.tags.length ? c.tags.map((t) => <small key={t}>{t}</small>) : '未设置'}
                </div>
              </div>
            </section>
            <section className="brief">
              <h3>
                <Sparkles size={16} />
                {pkt ? '交接摘要' : '最近诉求'}
              </h3>
              <p>{pkt?.goal || c.subject}</p>
              {pkt && (
                <div className="facts">
                  {pkt.findings?.map((v, i) => (
                    <p key={i}>{v}</p>
                  ))}
                  <small>转接原因</small>
                  <p>
                    {({ refund_request: '退款请求', complaint: '客户投诉' } as Record<string, string>)[
                      pkt.escalation_reason
                    ] || pkt.escalation_reason}
                  </p>
                  <small>建议操作</small>
                  <p>{pkt.recommended_action}</p>
                </div>
              )}
            </section>
            <section>
              <h3>
                <ShoppingBag size={16} />
                关联订单
              </h3>
              <button className="related" onClick={() => s.show('order', c.order)}>
                <ProductArt size={39} />
                <span>
                  {productBy(order.items[0].sku).name}
                  <small>
                    #{c.order} · {order.status_label}
                  </small>
                </span>
                <ChevronRight size={15} />
              </button>
            </section>
            {articles.length > 0 && (
              <section>
                <h3>
                  <BookOpen size={16} />
                  引用知识
                </h3>
                {articles.map((d) => (
                  <button className="resource" key={d.id} onClick={() => s.show('article', d.id)}>
                    <FileText size={15} />
                    {d.title}
                    <ArrowUpRight size={15} />
                  </button>
                ))}
              </section>
            )}
          </>
        ) : (
          <section>
            <h3>
              <Activity size={15} />
              Agent 运行记录
            </h3>
            <div className="timeline">
              {c.messages
                .filter((x) => x.info || x.role === 'event' || x.error)
                .map((x) => (
                  <div key={x.id}>
                    <b>{x.info || x.text}</b>
                    {x.tools?.length && x.tools.join(' → ') !== x.info ? (
                      <small>已执行 · {x.tools.join(' → ')}</small>
                    ) : null}
                    <small>
                      {x.time}　{x.via || '工作台'}{' '}
                      {x.latency !== undefined ? ' · ' + Math.round(x.latency) + ' ms' : ''}
                    </small>
                    {x.code && (
                      <code>
                        {x.sourceLabel} · {x.code}
                      </code>
                    )}
                    {x.usage && x.usage.prompt_tokens > 0 && (
                      <small>
                        输入 {x.usage.prompt_tokens} · 输出 {x.usage.completion_tokens} tokens
                      </small>
                    )}
                    {x.checked?.length ? <small>后端补调 · {x.checked.join(' / ')}</small> : null}
                    {x.runId && <code title={x.runId}>{x.runId.slice(0, 18)}</code>}
                    {x.packet?.handoff_id && <code>{x.packet.handoff_id}</code>}
                  </div>
                ))}
            </div>
            <p className="tip">
              会话由本机 RSI Closed-Loop Support Harness 处理，模型为 {modelName}。后端会在模型漏调时补齐必要调用。
            </p>
          </section>
        )}
      </div>
      {!s.closed && (
        <footer>
          <button
            className={s.queued ? 'dark' : 'soft'}
            disabled={s.busy || s.pending}
            onClick={() => s.transition(s.human ? 'ai' : 'manual')}
          >
            <Headset size={17} />
            {s.human ? '恢复 AI 接待' : '人工接手'}
          </button>
        </footer>
      )}
    </aside>
  )
}
function Dialog() {
  const s = useSpace(),
    m = s.modal,
    dialog = useRef<HTMLDialogElement>(null),
    [q, search] = useState('')
  const [results, setResults] = useState(docs)
  useEffect(() => {
    if (m !== 'library') return
    const ctrl = new AbortController()
    const timer = setTimeout(
      () =>
        call('knowledge?q=' + encodeURIComponent(q), undefined, ctrl.signal)
          .then((r) => r.json())
          .then(setResults)
          .catch(() => {
            if (!ctrl.signal.aborted) setResults([])
          }),
      160,
    )
    return () => {
      clearTimeout(timer)
      ctrl.abort()
    }
  }, [m, q])
  const clients = useMemo(
    () => Array.from(new Map(s.chats.map((c) => [c.customer, c])).values()),
    [s.chats],
  )
  const ord = orderBy(s.sel) || s.order,
    item = productBy(ord.items[0].sku),
    doc = docBy(s.sel)
  const title = {
    library: '知识库',
    people: '客户列表',
    settings: '联调设置',
    new: '新建会话',
    order: '订单详情',
    article: doc?.title || '引用来源',

    mode: '发言身份',
    help: '如何体验 RSI Closed-Loop Support Harness',
  }[m!]
  useEffect(() => {
    dialog.current?.showModal()
  }, [])
  return (
    <dialog
      ref={dialog}
      onCancel={() => s.open(null)}
      onClick={(e) => {
        if (e.target === dialog.current) s.open(null)
      }}
    >
      <div className="inside">
        <header>
          <h2>{title}</h2>
          <button className="icon" aria-label="关闭" onClick={() => s.open(null)}>
            <X size={18} />
          </button>
        </header>
        {m === 'mode' && (
          <div className="choices">
            <button onClick={() => s.changeRole('user')}>
              <UserRound />
              客户提问<small>向客服提问</small>
            </button>
            <button onClick={() => s.changeRole('agent')}>
              <Headset />
              客服回复<small>切换后人工接待</small>
            </button>
            <button onClick={() => s.changeRole('note')}>
              <NotebookPen />
              内部备注<small>仅客服可见</small>
            </button>
          </div>
        )}
        {(m === 'new' || m === 'people' || m === 'library') && (
          <>
            {m === 'new' && <p>选择一位示例客户，开启独立的会话。</p>}
            <label className="search">
              <Search size={16} />
              <input
                placeholder={m === 'library' ? '搜索政策或关键字' : '搜索客户或订单号'}
                value={q}
                onChange={(e) => search(e.target.value)}
              />
            </label>
            <div className="choices">
              {m === 'library'
                ? results.map((d) => (
                    <button key={d.id} onClick={() => s.show('article', d.id)}>
                      <FileText />
                      {d.title}
                      <ChevronRight />
                    </button>
                  ))
                : clients
                    .filter((x) =>
                      (x.name + x.customer + x.order).toLowerCase().includes(q.toLowerCase()),
                    )
                    .map((x) => (
                      <button key={x.id} onClick={() => (m === 'new' ? s.create(x) : s.jump(x))}>
                        <Avatar n={x.face} size={32} />
                        {x.name}
                        <small>
                          {x.customer} · {x.order}
                        </small>
                        <ChevronRight />
                      </button>
                    ))}
            </div>
          </>
        )}
        {m === 'order' && (
          <>
            <div className="inline-product">
              <ProductArt size={70} />
              <div>
                <b>{item.name}</b>
                <small>{item.description}</small>
              </div>
            </div>
            {Object.entries({
              订单编号: ord.order_id,
              订单状态: ord.status_label,
              商品金额: '¥' + ord.items[0].unit_price + ' × ' + ord.items[0].qty,
              快递信息: ord.logistics,
              创建时间: ord.timestamps.created_at?.replace('T', ' '),
              签收时间: ord.timestamps.delivered_at?.replace('T', ' '),
              示例退货截止日: ord.return_deadline,
            }).map(
              ([k, v]) =>
                v && (
                  <div className="line" key={k}>
                    <span>{k}</span>
                    <b>{v}</b>
                  </div>
                ),
            )}
            <div className="end">
              <button className="soft" onClick={() => s.copy(ord.order_id)}>
                <Copy size={14} />
                复制订单号
              </button>
              <button className="dark" onClick={() => s.show('article', 'return-policy')}>
                查看退换货政策
              </button>
            </div>
          </>
        )}
        {m === 'article' && doc && (
          <>
            <small className="doc-id">
              RSI Closed-Loop Support Harness　/　KB#{doc.id} · {doc.effective || '示例政策'}
            </small>
            <div className="doc">
              {doc.text
                .split('\n')
                .filter((line) => line.trim() && !line.startsWith('# '))
                .map((v, i) =>
                  v.startsWith('## ') ? (
                    <h3 key={i}>{v.slice(3)}</h3>
                  ) : (
                    <p key={i}>{v}</p>
                  ),
                )}
            </div>
            {!s.view && (
              <button className="soft" onClick={() => s.open('library')}>
                <BookOpen size={15} />
                全部知识
              </button>
            )}
          </>
        )}
        {m === 'settings' && (
          <>
            <h3>
              <Radio size={16} />
              {s.online ? modelName + ' 已连接' : '未能连接推理服务'}
            </h3>
            <p>
              所有 AI 对话均由 RSI Closed-Loop Support Harness 处理。工具运行在本机，对话和工具结果会发往已配置的模型服务。
              模型断开时页面会提示连接失败。
            </p>
            <div className="line">
              <span>深色模式</span>
              <input
                type="checkbox"
                aria-label="深色模式"
                checked={s.dark}
                onChange={(e) => s.setDark(e.target.checked)}
              />
            </div>

            {!s.online && location.protocol !== 'file:' && (
              <button className="soft" onClick={() => s.check()}>
                <RefreshCw size={14} />
                重新检查连接
              </button>
            )}
            <p>
              本机使用仓库的测试订单和知识库。确认转接会写入本地测试工单，不会真实退款或联系外部客服。服务重启后会话列表重新初始化。
            </p>
            <div className="choices">
              <button onClick={() => s.open('help')}>
                <CircleHelp />
                联调指南
                <ChevronRight />
              </button>
            </div>
          </>
        )}
        {m === 'help' && (
          <div className="doc">
            <h3>01　体验 AI 接待</h3>
            <p>在林小满的会话中，点开订单卡和政策引用，或输入「查询 A1001」。</p>
            <h3>02　转交人工</h3>
            <p>点击「申请退款」并确认转人工。查看右边的交接摘要，再选择「人工接手」。</p>
            <h3>03　对照客户视角</h3>
            <p>在输入框下方切换到内部备注，发送一条记录，再从顶部进入客户视角。客户只能看到公开对话。</p>
          </div>
        )}
      </div>
    </dialog>
  )
}
export default function App() {
  const s = useWorkspace()
  useEffect(() => {
    const esc = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !s.modal) {
        if (s.view) s.client(false)
        else if (s.list) s.setList(false)
        else if (innerWidth < 1150) s.details(false)
      }
    }
    document.addEventListener('keydown', esc)
    return () => document.removeEventListener('keydown', esc)
  }, [s.modal, s.view, s.list])
  return (
    <Space.Provider value={s}>
      {s.view ? (
        <div className="client-view">
          <header className="top">
            <div className="brand">
              <Mark />
              <b>RSI Closed-Loop Support Harness</b>
            </div>
            <button className="soft" onClick={() => s.client(false)}>
              <ArrowLeft size={16} />
              返回工作台
            </button>
          </header>
          <main className="client">
            <div className="main-head">
              <div className="flex">
                <Mark size={28} />
                <h2>在线客服</h2>
              </div>
              <Status c={s.c} />
            </div>
            <Thread key={'client' + s.c.id} />
          </main>
        </div>
      ) : (
        <div className={'app' + (s.list ? ' show-list' : '') + (s.showDetails ? ' show-info' : '')}>
          <Header />
          <div className="layout">
            <Rail />
            <List />
            <main className="focus">
              <MainHead />
              <Thread key={s.c.id + s.role} />
            </main>
            {s.showDetails && (
              <>
                <button className="shade" aria-label="收起面板" onClick={() => s.details(false)} />
                <Details />
              </>
            )}
          </div>
        </div>
      )}
      {s.modal && <Dialog key={s.modal + s.sel} />}
      {s.alert && (
        <div role="status" className="toast">
          {s.alert}
        </div>
      )}
    </Space.Provider>
  )
}
