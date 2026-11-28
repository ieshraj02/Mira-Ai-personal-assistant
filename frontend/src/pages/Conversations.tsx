import { HandsFreeSwitch } from '../components/HandsFree'
import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { useNavigate, useParams } from 'react-router-dom'
import { ApiError } from '../lib/api'
import { startTurn, type LiveTurn } from '../lib/chat'
import {
  endpoints,
  PROVIDER_LABEL,
  type ChatMsg,
  type Conversation,
  type RoutingMode,
} from '../lib/endpoints'
import { useSession } from '../lib/session'
import { useVoice } from '../lib/voice/VoiceProvider'

export function Conversations() {
  const { id } = useParams()
  const nav = useNavigate()
  const { rt, link, settings, capabilities } = useSession()
  const voice = useVoice()
  const [convs, setConvs] = useState<Conversation[]>([])
  const [messages, setMessages] = useState<ChatMsg[]>([])
  const [live, setLive] = useState<LiveTurn | null>(null)
  const [pending, setPending] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [mode, setMode] = useState<RoutingMode | ''>('')
  const turn = useRef<{ cancel: () => void } | null>(null)
  const bottom = useRef<HTMLDivElement>(null)
  const convId = id ?? null

  const loadConvs = useCallback(() => {
    endpoints.conversations().then(setConvs).catch(() => {})
  }, [])
  useEffect(() => {
    loadConvs()
  }, [loadConvs])
  useEffect(() => {
    if (!convId) {
      setMessages([])
      return
    }
    endpoints
      .messages(convId)
      .then(setMessages)
      .catch((e) => setError(e instanceof ApiError ? e.message : 'Could not load conversation.'))
  }, [convId])
  useEffect(
    () =>
      rt.subscribe((ev) => {
        if (ev.type === 'sync' && ev.entity === 'conversation') {
          loadConvs()
          if (ev.id === convId && !turn.current) endpoints.messages(convId!).then(setMessages)
        }
      }),
    [rt, convId, loadConvs],
  )
  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, live])

  // Voice transcripts arrive here when the voice system hands a final utterance to chat.
  const send = useCallback(
    (text: string, viaVoice = false) => {
      if (!text.trim() || turn.current) return
      setError(null)
      setPending(text)
      let currentConv = convId
      const handle = startTurn(
        rt,
        { text, conversationId: convId, mode: mode || undefined, voice: viaVoice },
        {
          onConversation: (cid) => {
            currentConv = cid
            if (cid !== convId) nav(`/conversations/${cid}`, { replace: true })
          },
          onUpdate: (l) => {
            setLive(l)
            if (viaVoice) voice.feedText(l.text)
          },
          onDone: (msg) => {
            turn.current = null
            setLive(null)
            setPending(null)
            if (viaVoice) voice.finishText(msg.content)
            if (currentConv) endpoints.messages(currentConv).then(setMessages)
            loadConvs()
          },
          onError: (m) => {
            turn.current = null
            setLive(null)
            setPending(null)
            setError(m)
            voice.abort()
            if (currentConv) endpoints.messages(currentConv).then(setMessages)
          },
          onCancelled: () => {
            turn.current = null
            setLive(null)
            setPending(null)
            if (currentConv) endpoints.messages(currentConv).then(setMessages)
          },
        },
      )
      if (!handle) {
        setPending(null)
        setError('Not connected to the server. Reconnecting; try again in a moment.')
        return
      }
      turn.current = handle
    },
    [rt, convId, mode, nav, loadConvs, voice],
  )

  useEffect(() => voice.onUtterance((t) => send(t, true)), [voice, send])
  useEffect(
    () =>
      voice.onBargeIn(() => {
        turn.current?.cancel()
      }),
    [voice],
  )

  function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const input = e.currentTarget.elements.namedItem('text') as HTMLTextAreaElement
    send(input.value)
    input.value = ''
  }

  const noChat = capabilities.length > 0 && !capabilities.find((c) => c.id === 'chat')?.available
  const name = settings?.assistant_name ?? 'MIRA'

  return (
    <div className="mx-auto flex h-[calc(100vh-5rem)] max-w-6xl gap-6">
      <aside className="hidden w-64 shrink-0 flex-col lg:flex">
        <button
          type="button"
          onClick={() => nav('/conversations')}
          className="mb-3 rounded-lg border border-line px-3 py-2 text-sm hover:border-cyan hover:text-cyan"
        >
          + New conversation
        </button>
        <ul className="flex-1 space-y-1 overflow-y-auto text-sm">
          {convs.map((c) => (
            <li key={c.id} className="group flex items-center">
              <button
                type="button"
                onClick={() => nav(`/conversations/${c.id}`)}
                className={`flex-1 truncate rounded-lg px-3 py-2 text-left ${
                  c.id === convId ? 'bg-cyan/10 text-cyan' : 'text-frost/80 hover:bg-white/5'
                }`}
              >
                {c.title}
              </button>
              <button
                type="button"
                aria-label={`Delete ${c.title}`}
                className="px-2 text-mist opacity-0 group-hover:opacity-100 hover:text-danger"
                onClick={async () => {
                  await endpoints.deleteConversation(c.id)
                  if (c.id === convId) nav('/conversations')
                  loadConvs()
                }}
              >
                ×
              </button>
            </li>
          ))}
        </ul>
      </aside>

      <section className="flex min-w-0 flex-1 flex-col">
        <div className="flex-1 space-y-5 overflow-y-auto pb-4" aria-live="polite">
          {noChat && (
            <div className="glass rounded-xl p-4 text-sm">
              {name} needs an AI provider key to talk. Add a Gemini key (enough for conversation)
              or a Claude key in <a className="text-cyan underline" href="/settings">Settings</a>.
            </div>
          )}
          {!convId && !pending && !noChat && (
            <p className="pt-16 text-center text-mist">
              Ask {name} anything. Type below, or use the microphone.
            </p>
          )}
          {messages.map((m) => (
            <Bubble key={m.id} m={m} name={name} />
          ))}
          {pending && !messages.some((m) => m.role === 'user' && m.content === pending) && (
            <Bubble
              m={{
                id: 'pending',
                role: 'user',
                content: pending,
                provider: null,
                model: null,
                meta: {},
                feedback: null,
                created_at: '',
              }}
              name={name}
            />
          )}
          {live && (
            <div className="max-w-3xl">
              <div className="mb-1 flex flex-wrap items-center gap-2 text-xs text-mist">
                <span className="font-medium text-cyan">{name}</span>
                {live.route && (
                  <span>
                    {live.route.collaborate
                      ? 'Gemini research → Claude'
                      : PROVIDER_LABEL[live.route.providers[0]]}{' '}
                    · {live.route.category}
                    {live.route.web_search && ' · web search'}
                  </span>
                )}
              </div>
              {live.route?.limited && <Notice>{live.route.limited}</Notice>}
              {live.fallback && <Notice>{live.fallback}</Notice>}
              <div className="prose-mira">
                {live.text ? (
                  <Markdown remarkPlugins={[remarkGfm]}>{live.text}</Markdown>
                ) : (
                  <span className="animate-pulse text-mist">{live.status ?? 'Thinking…'}</span>
                )}
              </div>
            </div>
          )}
          {error && (
            <p role="alert" className="rounded-lg bg-danger/10 px-3 py-2 text-sm text-danger">
              {error}
            </p>
          )}
          <div ref={bottom} />
        </div>

        <form onSubmit={onSubmit} className="glass flex items-end gap-2 rounded-2xl p-2">
          <select
            aria-label="Model"
            value={mode}
            onChange={(e) => setMode(e.target.value as RoutingMode | '')}
            className="rounded-lg bg-transparent px-2 py-2 text-xs text-mist outline-none"
          >
            <option value="">Default ({settings?.routing_mode ?? 'auto'})</option>
            <option value="auto">Auto</option>
            <option value="claude">Claude only</option>
            <option value="gemini">Gemini only</option>
          </select>
          <textarea
            name="text"
            rows={1}
            placeholder={`Message ${name}…`}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault()
                e.currentTarget.form?.requestSubmit()
              }
            }}
            className="max-h-40 flex-1 resize-none bg-transparent px-2 py-2 outline-none placeholder:text-mist/60"
          />
          <MicButton />
          <HandsFreeSwitch compact />
          {live || pending ? (
            <button
              type="button"
              onClick={() => turn.current?.cancel()}
              className="rounded-lg bg-danger/20 px-3 py-2 text-sm text-danger"
            >
              Stop
            </button>
          ) : (
            <button
              type="submit"
              disabled={link !== 'online'}
              className="rounded-lg bg-gradient-to-r from-cyan to-violet px-4 py-2 text-sm font-medium text-void disabled:opacity-50"
            >
              Send
            </button>
          )}
        </form>
      </section>
    </div>
  )
}

function MicButton() {
  const voice = useVoice()
  const active = voice.state === 'listening'
  return (
    <button
      type="button"
      aria-label={active ? 'Stop listening' : 'Start listening'}
      aria-pressed={active}
      onClick={() => (active ? voice.stopListening() : voice.startListening())}
      className={`rounded-lg px-3 py-2 text-sm ${
        active ? 'bg-cyan/20 text-cyan' : 'text-mist hover:text-cyan'
      }`}
      title={voice.unavailableReason ?? undefined}
      disabled={!!voice.unavailableReason}
    >
      {active ? '● Listening' : 'Mic'}
    </button>
  )
}

function Notice({ children }: { children: React.ReactNode }) {
  return <p className="mb-2 rounded-md bg-amber-400/10 px-2 py-1 text-xs text-amber-300">{children}</p>
}

function Bubble({ m, name }: { m: ChatMsg; name: string }) {
  const [fb, setFb] = useState(m.feedback)
  if (m.role === 'user') {
    return (
      <div className="ml-auto max-w-2xl rounded-2xl rounded-br-sm bg-azure/20 px-4 py-2.5 whitespace-pre-wrap">
        {m.content}
      </div>
    )
  }
  const route = m.meta.route
  async function rate(v: 1 | -1) {
    const next = fb === v ? 0 : v
    await endpoints.feedback(m.id, next)
    setFb(next || null)
  }
  return (
    <div className="max-w-3xl">
      <div className="mb-1 flex flex-wrap items-center gap-2 text-xs text-mist">
        <span className="font-medium text-cyan">{name}</span>
        {m.provider && (
          <span
            className="rounded border border-line px-1.5"
            title={route ? route.reasons.join('\n') : undefined}
          >
            {PROVIDER_LABEL[m.provider] ?? m.provider} · {m.model}
          </span>
        )}
        {route && <span>{route.category}</span>}
        {m.meta.usage && <span>{(m.meta.usage.latency_ms / 1000).toFixed(1)}s</span>}
        {m.meta.memories_used ? <span>· used {m.meta.memories_used} memories</span> : null}
      </div>
      {m.meta.fallback_from && (
        <Notice>
          {PROVIDER_LABEL[m.meta.fallback_from]} was unavailable, so{' '}
          {PROVIDER_LABEL[m.provider ?? '']} answered.
        </Notice>
      )}
      {route?.limited && <Notice>{route.limited}</Notice>}
      <div className="prose-mira">
        <Markdown remarkPlugins={[remarkGfm]}>{m.content}</Markdown>
      </div>
      {m.meta.interrupted && <p className="text-xs text-mist">(interrupted)</p>}
      {m.meta.citations && m.meta.citations.length > 0 && (
        <ol className="mt-2 space-y-0.5 text-xs text-mist">
          {m.meta.citations.map((c, i) => (
            <li key={c.url}>
              [{i + 1}]{' '}
              <a href={c.url} target="_blank" rel="noreferrer noopener" className="text-cyan underline">
                {c.title || c.url}
              </a>
            </li>
          ))}
        </ol>
      )}
      <div className="mt-1 flex gap-2 text-xs text-mist">
        <button type="button" aria-label="Good answer" onClick={() => rate(1)} className={fb === 1 ? 'text-ok' : 'hover:text-frost'}>
          ▲
        </button>
        <button type="button" aria-label="Bad answer" onClick={() => rate(-1)} className={fb === -1 ? 'text-danger' : 'hover:text-frost'}>
          ▼
        </button>
      </div>
    </div>
  )
}
