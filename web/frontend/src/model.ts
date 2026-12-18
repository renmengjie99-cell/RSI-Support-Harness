export type Order = {
  order_id: string
  items: { sku: string; qty: number; unit_price: number }[]
  status: string
  status_label: string
  logistics: string
  return_deadline?: string
  timestamps: { created_at?: string; shipped_at?: string; delivered_at?: string }
}
export type Knowledge = { id: string; title: string; text: string; source: string; effective: string }
export type Product = {
  sku: string
  name: string
  description: string
  price: number
  stock: number
  attributes: Record<string, string>
}
const orders: Order[] = [],
  products: Product[] = []
export const docs: Knowledge[] = []
export const initial: Chat[] = []
export const orderBy = (id: string) => orders.find((o) => o.order_id === id)!
export const productBy = (id: string) => products.find((p) => p.sku === id)!
export const docBy = (id: string) => docs.find((d) => d.id === id)
export const uid = () =>
  crypto.randomUUID?.() ??
  Array.from(crypto.getRandomValues(new Uint32Array(4)), (i) => i.toString(16)).join('')
export const clock = () => new Date().toTimeString().slice(0, 5)
export type State = 'ai' | 'confirm' | 'queue' | 'manual' | 'done'
export type Role = 'user' | 'ai' | 'agent' | 'note' | 'event'
export type Packet = {
  goal: string
  findings: string[]
  recommended_action: string
  escalation_reason: string
  ticket_id?: string
  handoff_id?: string
}
export type Entry = {
  id: string
  role: Role
  time: string
  text: string
  ref?: string
  code?: string
  order?: string
  product?: string
  action?: 'confirm' | 'handoff'
  packet?: Packet
  info?: string
  via?: 'API'
  orderData?: Order
  confirmation?: string
  tools?: string[]
  checked?: string[]
  references?: string[]
  sourceLabel?: string
  usage?: { prompt_tokens: number; completion_tokens: number }
  runId?: string
  latency?: number
  error?: boolean
  ask?: string
}
export type Chat = {
  version?: number
  id: string
  customer: string
  name: string
  face: number
  order: string
  subject: string
  tags: string[]
  state: State
  messages: Entry[]
  unread?: boolean
  packet?: Packet
  prior?: State
}
export const states: Record<State, string> = {
  ai: 'AI 接待中',
  confirm: '待客户确认',
  queue: '待接手',
  manual: '人工接待中',
  done: '已解决',
}
export const msg = (role: Role, text: string, extra: Partial<Entry> = {}): Entry => ({
  id: uid(),
  role,
  text,
  time: clock(),
  ...extra,
})

export function remember(o: Order) {
  const prior = orderBy(o.order_id)
  if (prior) Object.assign(prior, o)
  else orders.push(o)
}
export function rememberChat(c: Chat) {
  for (const m of c.messages) if (m.orderData) remember(m.orderData)
  return c
}
export async function call(path: string, body?: object, signal?: AbortSignal) {
  const res = await fetch('/api/' + path, {
    method: body ? 'POST' : 'GET',
    headers: { 'Content-Type': 'application/json' },
    body: body ? JSON.stringify(body) : undefined,
    signal: signal || AbortSignal.timeout(16000),
  })
  if (!res.ok) {
    const d = await res.json().catch(() => ({}))
    throw Error(typeof d.detail === 'string' ? d.detail : '后端请求失败，请检查本机服务。')
  }
  return res
}
export let modelName = ''
export async function bootstrap() {
  const data = await (await call('workspace')).json()
  modelName = data.model
  orders.push(...data.orders)
  products.push(...data.products)
  docs.push(...data.docs)
  initial.push(...data.chats.map(rememberChat))
}
export async function runTurn(
  body: object,
  stream: boolean,
  signal: AbortSignal,
  step: (text: string, tool: string) => void,
): Promise<Chat> {
  const res = await call(stream ? 'chat/stream' : 'chat', body, signal)
  if (!stream) return rememberChat(await res.json())
  if (!res.body) throw Error('未收到流式内容')
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader()
  let buf = '',
    final: Chat | undefined
  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      buf += value
      const blocks = buf.split(/\r?\n\r?\n/)
      buf = blocks.pop() || ''
      for (const b of blocks) {
        const type = b.match(/^event: *(.*)$/m)?.[1]?.trim(),
          data = b.match(/^data: *(.*)$/m)?.[1]?.trim()
        if (!data || data === '[DONE]') continue
        const obj = JSON.parse(data)
        if (type === 'token') step(obj.text || '', '')
        if (type === 'tool') step('', obj.name)
        if (type === 'error') throw Error(obj.error || '本轮服务异常')
        if (type === 'meta') final = obj
      }
    }
  } finally {
    reader.releaseLock()
  }
  if (!final) throw Error('连接提前断开，请刷新查看服务端结果。')
  return rememberChat(final)
}
