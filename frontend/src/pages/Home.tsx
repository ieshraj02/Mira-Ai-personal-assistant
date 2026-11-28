import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Orb } from '../components/Orb'
import { Pill } from '../components/ui'
import { HandsFreeSwitch } from '../components/HandsFree'
import { STATE_LABEL, type AssistantState } from '../lib/assistantState'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import { useSession } from '../lib/session'
import { useVoice } from '../lib/voice/VoiceProvider'

function greeting(d = new Date()) {
  const h = d.getHours()
  return h < 5 ? 'Up late' : h < 12 ? 'Good morning' : h < 18 ? 'Good afternoon' : 'Good evening'
}

export function Home() {
  const { user } = useAuth()
  const { link, settings, capabilities, pendingApprovals } = useSession()
  const voice = useVoice()
  const [checks, setChecks] = useState<Record<string, { status: string }> | null>(null)

  useEffect(() => {
    api
      .health()
      .then((h) => setChecks(h.checks))
      .catch(() => setChecks(null))
  }, [link])

  const state: AssistantState =
    link === 'offline'
      ? 'error'
      : voice.state === 'idle' && pendingApprovals > 0
        ? 'awaiting_approval'
        : voice.state
  const name = settings?.assistant_name ?? 'MIRA'
  const chatCap = capabilities.find((c) => c.id === 'chat')
  const chatReady = chatCap?.available
  const has = (id: string) => capabilities.find((c) => c.id === id)?.available
  // No Claude or Gemini key: answers come from the small free model on the server.
  const builtInOnly = chatReady && has('local_brain') && !has('web_search') && !has('deep_reasoning')

  return (
    <div className="mx-auto flex max-w-3xl flex-col items-center pt-6 text-center md:pt-12">
      <button
        type="button"
        aria-label={voice.state === 'idle' ? `Talk to ${name}` : 'Stop'}
        onClick={() => (voice.state === 'idle' ? voice.startListening() : voice.abort())}
        className="rounded-full focus-visible:outline-2 focus-visible:outline-cyan"
      >
        <Orb state={state} level={voice.level} />
      </button>
      <h1 className="mt-6 font-display text-2xl font-light md:text-3xl">
        {greeting()}, {user?.username}.
      </h1>
      <p className="mt-2 text-mist">
        {link === 'offline'
          ? 'I’ve lost my connection to the server. Reconnecting…'
          : voice.transcript && voice.state !== 'idle'
            ? `“${voice.transcript}”`
            : chatReady
              ? `${STATE_LABEL[state]}. Tap the orb to talk to ${name}, or open a conversation.`
              : (chatCap?.reason ?? 'Getting ready…')}
      </p>
      {builtInOnly && (
        <p className="mt-2 max-w-md text-xs text-amber-300">
          Using the free built-in model: fine for everyday chat, but slower and much less capable.
          Add a Gemini or Claude key in Settings for better answers and live web search.
        </p>
      )}
      <div className="mt-5">
        <HandsFreeSwitch />
      </div>
      {voice.error && <p className="mt-1 text-sm text-danger">{voice.error}</p>}
      {pendingApprovals > 0 && (
        <Link to="/tasks" className="mt-2 text-sm text-amber-300 underline">
          {pendingApprovals === 1
            ? 'A task step is waiting for your approval'
            : `${pendingApprovals} task steps are waiting for your approval`}
        </Link>
      )}
      <div className="mt-4 flex gap-3 text-sm">
        <Link to="/conversations" className="text-cyan underline">
          Conversations
        </Link>
        {!chatReady && (
          <Link to="/settings" className="text-cyan underline">
            Settings
          </Link>
        )}
      </div>

      <section aria-label="System status" className="glass mt-10 w-full rounded-2xl p-5 text-left">
        <h2 className="mb-3 text-xs uppercase tracking-wider text-mist">System status</h2>
        <ul className="grid gap-2 text-sm sm:grid-cols-3">
          <Status label="Realtime link" ok={link === 'online'} value={link} />
          <Status label="Database" ok={checks?.database?.status === 'ok'} value={checks?.database?.status ?? 'unknown'} />
          <Status
            label="Vector memory store"
            ok={checks?.pgvector?.status === 'ok'}
            value={checks?.pgvector?.status ?? 'unknown'}
          />
        </ul>
        <h2 className="mt-5 mb-2 text-xs uppercase tracking-wider text-mist">Features</h2>
        <ul className="grid gap-1.5 text-sm sm:grid-cols-2">
          {capabilities.map((c) => (
            <li key={c.id} className="flex items-start gap-2" title={c.reason ?? undefined}>
              <Pill ok={c.available}>{c.available ? 'On' : 'Off'}</Pill>
              <span className={c.available ? '' : 'text-mist'}>{c.label}</span>
            </li>
          ))}
        </ul>
      </section>
    </div>
  )
}

function Status({ label, ok, value }: { label: string; ok: boolean; value: string }) {
  return (
    <li className="flex items-center justify-between rounded-lg border border-line px-3 py-2">
      <span className="text-frost/90">{label}</span>
      <span className={`flex items-center gap-2 ${ok ? 'text-ok' : 'text-danger'}`}>
        <span className={`h-1.5 w-1.5 rounded-full ${ok ? 'bg-ok' : 'bg-danger'}`} />
        {value}
      </span>
    </li>
  )
}
