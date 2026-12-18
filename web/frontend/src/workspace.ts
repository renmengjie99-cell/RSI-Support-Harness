import { createContext, useContext, useEffect, useRef, useState } from 'react'
import { Chat, Role, initial, runTurn, call, rememberChat, remember, orderBy, msg } from './model'
type Dialog = 'library' | 'people' | 'settings' | 'help' | 'new' | 'order' | 'article' | 'mode' | null
export function useWorkspace() {
  const [chats, set] = useState(initial),
    [active, setActive] = useState(
      () => initial.find((x) => x.id === sessionStorage.getItem('sl-live-active'))?.id || initial[0].id,
    )
  const c = chats.find((x) => x.id === active) || chats[0]
  const [modal, open] = useState<Dialog>(null),
    [sel, select] = useState(''),
    [tab, setTab] = useState(0)
  const [showDetails, details] = useState(() => innerWidth >= 1150),
    [list, setList] = useState(false)
  const [view, client] = useState(false),
    [alert, notify] = useState(''),
    [online, setOnline] = useState(false)
  const [mode, setMode] = useState<Role>(c.state === 'manual' ? 'agent' : 'user')
  const [dark, setDark] = useState(() => localStorage.getItem('sl-theme') === 'dark')
  useEffect(() => {
    document.documentElement.classList.toggle('night', dark)
    localStorage.setItem('sl-theme', dark ? 'dark' : 'light')
  }, [dark])
  const [running, setRunning] = useState<string[]>([]),
    jobs = useRef(new Map<string, AbortController>())
  const busy = running.includes(c.id),
    pending = c.state === 'confirm',
    human = c.state === 'manual',
    closed = c.state === 'done',
    queued = c.state === 'queue'
  const role = view ? 'user' : mode === 'note' ? 'note' : human && mode !== 'user' ? 'agent' : 'user'
  const toast = (s: string) => notify(s)
  const show = async (m: Dialog, id = '') => {
    if (m === 'order') {
      try {
        remember(await (await call('sessions/' + c.id + '/orders/' + encodeURIComponent(id))).json())
      } catch {
        toast('订单不存在或不属于当前客户。')
        return
      }
    }
    select(id)
    open(m)
  }
  useEffect(() => {
    if (!alert) return
    const i = setTimeout(() => notify(''), 3500)
    return () => clearTimeout(i)
  }, [alert])
  async function check() {
    try {
      setOnline((await (await call('health')).json()).connected === true)
    } catch {
      setOnline(false)
    }
  }
  useEffect(() => {
    check()
    const timer = setInterval(check, 30000)
    const onResize = () => {
      details(innerWidth >= 1150)
      setList(false)
    }
    window.addEventListener('resize', onResize)
    return () => {
      window.removeEventListener('resize', onResize)
      clearInterval(timer)
    }
  }, [])
  function replace(x: Chat) {
    set((old) => old.map((v) => (v.id === x.id ? x : v)))
  }
  function jump(x: Chat) {
    sessionStorage.setItem('sl-live-active', x.id)
    setActive(x.id)
    setMode(x.state === 'manual' ? 'agent' : 'user')
    setTab(0)
    open(null)
    setList(false)
    if (innerWidth < 1150) details(false)
  }
  async function create(x: Chat) {
    try {
      const fresh: Chat = await (await call('sessions', { customer_id: x.customer })).json()
      set((old) => [fresh, ...old])
      jump(fresh)
    } catch {
      toast('新会话创建失败，请检查本机后端。')
    }
  }
  useEffect(() => {
    const id = c.id
    const poll = async () => {
      if (document.hidden || jobs.current.has(id)) return
      try {
        const next: Chat = await (await call('sessions/' + id)).json()
        if (!jobs.current.has(id))
          set((old) =>
            old.map((x) =>
              x.id === id && (next.version || 0) > (x.version || 0) ? rememberChat(next) : x,
            ),
          )
      } catch {}
    }
    const timer = setInterval(poll, 3000)
    return () => clearInterval(timer)
  }, [c.id])
  async function send(
    input: string,
    decision?: 'confirm' | 'cancel',
    as: Role = role,
    retry = false,
    action?: string,
  ) {
    const q = input.trim(),
      id = c.id
    if (jobs.current.has(id) || (!action && !decision && !q) || (!decision && pending)) return
    const ctrl = new AbortController()
    jobs.current.set(id, ctrl)
    setRunning((a) => [...a, id])
    const timer = setTimeout(() => ctrl.abort(), 195000)
    const stream = !decision && !action && as === 'user' && c.state === 'ai'
    const temp = msg('ai', '', { via: 'API', info: '模型推理中' })
    const original = retry ? c.messages.filter((x) => !x.error) : c.messages
    const draft = [...original, ...(q && !retry ? [msg(as, q)] : [])]
    const update = (text: string, info: string) =>
      replace({ ...c, messages: [...draft, { ...temp, text, info }] })
    if (stream) update('', '模型推理中')
    let buffer = '',
      info = '模型推理中'
    try {
      const confirmation = decision
        ? c.messages.filter((m) => m.confirmation).at(-1)?.confirmation
        : undefined
      const result = await runTurn(
        {
          session_id: id,
          customer_id: c.customer,
          version: c.version || 0,
          message: q,
          decision,
          confirmation,
          role: as,
          action,
        },
        stream,
        ctrl.signal,
        (piece, tool) => {
          if (tool) {
            buffer = ''
            info = '调用 ' + tool
          }
          buffer += piece
          update(buffer.replace(/\[(?:KB|P)#[^\]]*(?:\]|$)/g, ''), info)
        },
      )
      replace(result)
      if (result.state === 'manual' && action) setMode('agent')
      if (action === 'ai' || action === 'done') setMode('user')
      if (result.state === 'queue') setTab(0)
      if (stream) setOnline(true)
    } catch (e) {
      const text = ctrl.signal.aborted
        ? '已停止接收。服务端可能仍在处理，请稍后刷新。'
        : e instanceof Error
          ? e.message
          : '服务端连接失败'
      if (stream) replace({ ...c, messages: [...draft, msg('ai', text, { error: true, ask: q })] })
      toast(text)
      check()
    } finally {
      clearTimeout(timer)
      jobs.current.delete(id)
      setRunning((a) => a.filter((k) => k !== id))
    }
  }
  async function transition(next: 'manual' | 'ai' | 'done' | 'resume') {
    await send('', undefined, 'user', false, next)
  }
  async function changeRole(r: Role) {
    open(null)
    if (r === 'agent' && !human) await transition('manual')
    else setMode(r)
  }
  function copy(value: string) {
    navigator.clipboard.writeText(value).then(
      () => toast('已复制 ' + value),
      () => toast('请手动复制'),
    )
  }
  return {
    chats,
    c,
    view,
    client,
    mode,
    changeRole,
    modal,
    open,
    show,
    sel,
    select,
    tab,
    setTab,
    showDetails,
    details,
    list,
    setList,
    alert,
    online,
    check,
    role,
    toast,
    copy,
    busy,
    pending,
    queued,
    closed,
    human,
    jump,
    create,
    transition,
    send,
    dark,
    setDark,
    cancel: () => jobs.current.get(c.id)?.abort(),
    decision: (d: 'confirm' | 'cancel') => send('', d),
    order: orderBy(c.order),
  }
}
export const Space = createContext<ReturnType<typeof useWorkspace>>(null!)
export const useSpace = () => useContext(Space)
