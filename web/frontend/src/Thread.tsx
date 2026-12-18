import { useMemo, useLayoutEffect, useRef } from 'react'
import {
  AssistantRuntimeProvider,
  ThreadPrimitive,
  ComposerPrimitive,
  MessagePrimitive,
  useExternalStoreRuntime,
  useAuiState,
} from '@assistant-ui/react'
import {
  ArrowUp,
  ArrowUpRight,
  BookOpen,
  Check,
  ChevronDown,
  Headset,
  FileText,
  RotateCcw,
  PackageCheck,
  Square,
  UserRound,
  Undo2,
  ShieldCheck,
  ReceiptText,
  MessagesSquare,
  NotebookPen,
  ArrowDown,
} from 'lucide-react'
import { docBy, Entry, productBy, orderBy, modelName } from './model'
import { useSpace } from './workspace'
import { Avatar, Mark, ProductArt } from './Art'
export function OrderCard({ id }: { id: string }) {
  const o = orderBy(id),
    { show } = useSpace(),
    p = productBy(o.items[0].sku)
  const steps = [
    ['已下单', o.timestamps.created_at],
    ['已发货', o.timestamps.shipped_at],
    ['已签收', o.timestamps.delivered_at],
  ]
  return (
    <button className="ordercard" onClick={() => show('order', id)}>
      <span className="product-head">
        <ProductArt size={48} />
        <span className="pname">
          {p.name}
          <small>
            #{id}　·　¥{p.price} × {o.items[0].qty}
          </small>
        </span>
        <span className={'badge ' + (o.status === 'delivered' ? 'ai' : '')}>{o.status_label}</span>
        <ArrowUpRight size={15} />
      </span>
      {['shipped', 'paid', 'delivered', 'created'].includes(o.status) && (
        <span className="steps">
          {steps.map(([t, date], i) => (
            <span key={t} className={date ? 'completed' : ''}>
              <i>{date && <Check size={9} strokeWidth={3.5} />}</i>
              <b>{t}</b>
              <small>{date?.slice(5, 10).replace('-', '/') || '待更新'}</small>
              {i < 2 && <em className={steps[i + 1][1] ? 'green' : ''} />}
            </span>
          ))}
        </span>
      )}
    </button>
  )
}
function Message() {
  const s = useSpace(),
    { c, view } = s
  const id = useAuiState((a) => a.message.id)
  const m = c.messages.find((x) => x.id === id)
  if (!m) return null
  if (m.role === 'event')
    return (
      <div className="divider">
        <span>{m.text}</span>
      </div>
    )
  const user = m.role === 'user',
    ai = m.role === 'ai',
    note = m.role === 'note',
    current = c.messages.filter((x) => x.action === 'confirm').at(-1)?.id === m.id
  const sources = (m.references || [])
      .map((key) => docBy(key.slice(3).replace(/-\d+$/, '')))
      .filter((d) => !!d),
    item = m.product && productBy(m.product)
  const face = ai ? <Mark size={30} /> : <Avatar n={user ? c.face : 8} size={30} />
  return (
    <MessagePrimitive.Root className={'message ' + m.role + (m.error ? ' error' : '')}>
      {face}
      <div className="message-body">
        <div className="author">
          {ai ? 'RSI Closed-Loop Support Harness' : user ? (view ? '我' : c.name) : note ? '内部备注' : '客服小周'}
          {ai && <b className="ai-icon">AI</b>}
          <time>{m.time}</time>
          {note && <span>仅客服可见</span>}
        </div>
        <div className="words">
          {m.text ? (
            m.text
              .split(/(7 天内|7 天|七天无理由退货)/)
              .map((r, i) => (i % 2 ? <strong key={i}>{r}</strong> : r))
          ) : (
            <span className="typing">
              {!view && m.info && <small>{m.info}</small>}
              <i />
              <i />
              <i />
            </span>
          )}
        </div>
        {m.order && <OrderCard id={m.order} />}
        {item && (
          <div className="inline-product">
            <ProductArt />
            <div>
              <b>
                {item.name}　¥{item.price}
              </b>
              <small>
                {Object.entries(item.attributes)
                  .map(([k, v]) => k + ' ' + v)
                  .join(' · ')}
              </small>
            </div>
          </div>
        )}
        {sources.map((doc) => (
          <button
            key={doc.id}
            className="citation"
            title={m.sourceLabel + ' · ' + doc.title}
            onClick={() => s.show('article', doc.id)}
          >
            <BookOpen size={14} />
            {m.sourceLabel === '检索依据' ? '检索依据 · ' : ''}
            {doc.title}
            <ArrowUpRight size={13} />
          </button>
        ))}
        {m.action === 'confirm' && current && s.pending && (
          <section className="action-card">
            <div>
              <Headset size={17} /> 确认转交人工客服？
            </div>
            <p>将转交当前会话的相关信息。此操作不会直接退款。</p>
            <footer>
              <button className="soft" disabled={s.busy} onClick={() => s.decision('cancel')}>
                取消
              </button>
              <button className="dark" disabled={s.busy} onClick={() => s.decision('confirm')}>
                确认转人工
              </button>
            </footer>
          </section>
        )}
        {m.packet && (
          <section className="action-card packet">
            <div>
              <Headset size={17} /> 人工服务单{' '}
              {m.packet.ticket_id && <small>#{m.packet.ticket_id}</small>}
            </div>
            {!view && (
              <p>
                {m.packet.goal}　{m.packet.recommended_action}
              </p>
            )}
            {s.queued && m.packet.handoff_id === c.packet?.handoff_id && !view && (
              <footer>
                <button className="dark" onClick={() => s.transition('manual')}>
                  接手会话
                </button>
              </footer>
            )}
          </section>
        )}
        {m.error && m.ask && (
          <button className="citation" onClick={() => s.send(m.ask!, undefined, 'user', true)}>
            <RotateCcw size={13} />
            重试
          </button>
        )}
      </div>
    </MessagePrimitive.Root>
  )
}
const convert = (m: Entry) => ({
  id: m.id,
  role: m.role === 'user' ? ('user' as const) : ('assistant' as const),
  content: [{ type: 'text' as const, text: m.text || ' ' }],
})
function Composer() {
  const s = useSpace(),
    { role, busy, c, view, closed, human, queued, pending } = s
  const guest = role === 'user',
    note = role === 'note'
  const kits = guest
    ? ([
        [Undo2, '申请退款', '我想申请订单 ' + c.order + ' 的退款，请帮我处理。'],
        [PackageCheck, '查订单', '请帮我查询订单 ' + c.order + ' 的状态和物流。'],
        [ShieldCheck, '退货政策', '耳机拆封了还可以退货吗？'],
        [Headset, '转人工', '请帮我转人工客服。'],
      ] as const)
    : []
  if (closed)
    return (
      <div className="status-bar">
        <Check /> 此会话已解决{' '}
        {!view && (
          <button className="soft" onClick={() => s.transition('resume')}>
            重新打开
          </button>
        )}
      </div>
    )
  if (pending) return <div className="status-bar">请在上方卡片中确认或取消转接</div>
  if (!view && queued && !note)
    return (
      <div className="status-bar">
        <Headset size={18} />
        等待人工客服接手
        <button className="dark" onClick={() => s.transition('manual')}>
          接手会话
        </button>
      </div>
    )
  return (
    <div className="foot">
      {guest && !human && !queued && (
        <div className="quick">
          {kits.map(([Icon, t, q]) => (
            <button key={t} onClick={() => s.send(q)} disabled={busy}>
              <Icon size={14} />
              {t}
            </button>
          ))}
        </div>
      )}
      <ComposerPrimitive.Root className={'compose' + (note ? ' yellow' : '')}>
        <ComposerPrimitive.Input
          aria-label="消息输入框"
          disabled={busy}
          maxRows={4}
          maxLength={1600}
          placeholder={
            view
              ? '输入你的问题…'
              : note
                ? '添加内部备注，仅客服可见…'
                : guest
                  ? '输入客户消息，发送给 RSI Closed-Loop Support Harness…'
                  : '回复 ' + c.name + '…'
          }
        />
        <div className="toolbar">
          {!view ? (
            <button className="role" type="button" onClick={() => s.open('mode')} disabled={busy}>
              {guest ? <UserRound /> : note ? <NotebookPen /> : <Headset />}
              {guest ? '客户提问' : note ? '内部备注' : '客服回复'}
              <ChevronDown size={14} />
            </button>
          ) : (
            <span className="hint">RSI Closed-Loop Support Harness · {modelName.replace(/-Instruct$/, '')}</span>
          )}
          <div className="flex">
            <span className="shortcut">Shift + Enter 换行</span>
            {busy ? (
              <button
                type="button"
                className="send"
                onClick={s.cancel}
                title="停止接收，后台仍会完成本轮"
              >
                <Square size={14} fill="currentColor" />
              </button>
            ) : (
              <ComposerPrimitive.Send className="send" aria-label="发送消息" title="发送消息">
                <ArrowUp size={19} strokeWidth={2.2} />
              </ComposerPrimitive.Send>
            )}
          </div>
        </div>
      </ComposerPrimitive.Root>
    </div>
  )
}
export default function Thread() {
  const s = useSpace(),
    { c, view } = s
  const data = useMemo(
    () => (view ? c.messages.filter((x) => x.role !== 'note') : c.messages),
    [c.messages, view],
  )
  const runtime = useExternalStoreRuntime<Entry>({
    messages: data,
    convertMessage: convert,
    isRunning: s.busy,
    onNew: async (m) => {
      const value = m.content.find((p) => p.type === 'text')
      if (value?.type === 'text') await s.send(value.text)
    },
    onCancel: async () => s.cancel(),
  })
  const scroll = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const el = scroll.current
    if (!el) return
    el.scrollTop = el.scrollHeight
  }, [data.length, s.pending, s.busy])
  return (
    <AssistantRuntimeProvider runtime={runtime}>
      <ThreadPrimitive.Root className="thread">
        <ThreadPrimitive.Viewport className="history" ref={scroll}>
          <div className="stream">
            {data.length ? (
              <>
                <div className="divider">
                  <span>
                    {view ? '本次咨询' : '会话开始'}　{data[0]?.time}
                  </span>
                </div>
                <ThreadPrimitive.Messages components={{ Message }} />
              </>
            ) : (
              <div className="welcome">
                <Mark size={49} />
                <h2>你好，有什么可以帮你？</h2>
                <p>可以查询订单，也可以了解耳机的使用和售后政策。</p>
                {[
                  [PackageCheck, '查询订单 ' + c.order],
                  [FileText, '拆封了还能退货吗？'],
                  [MessagesSquare, '介绍一下 ' + orderBy(c.order).items[0].sku + ' 耳机'],
                ].map(([Icon, text]) => {
                  const I = Icon as typeof PackageCheck
                  return (
                    <button key={String(text)} className="soft" onClick={() => s.send(String(text))}>
                      <I size={16} />
                      {String(text)}
                      <ArrowUpRight size={14} />
                    </button>
                  )
                })}
              </div>
            )}
          </div>
          <ThreadPrimitive.ScrollToBottom className="jump-bottom" aria-label="回到最新消息">
            <ArrowDown size={16} />
          </ThreadPrimitive.ScrollToBottom>
        </ThreadPrimitive.Viewport>
        <Composer />
      </ThreadPrimitive.Root>
    </AssistantRuntimeProvider>
  )
}
