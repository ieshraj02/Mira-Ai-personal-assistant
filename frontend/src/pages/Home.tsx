import { useEffect, useState } from 'react'
import { Orb } from '../components/Orb'
import { STATE_LABEL, type AssistantState } from '../lib/assistantState'
import { api } from '../lib/api'
import { useAuth } from '../lib/auth'
import type { LinkState } from '../lib/realtime'

function greeting(d = new Date()) {
  const h = d.getHours()
  return h < 5 ? 'Up late' : h < 12 ? 'Good morning' : h < 18 ? 'Good afternoon' : 'Good evening'
}

export function Home({ link }: { link: LinkState }) {
  const { user } = useAuth()
  const [checks, setChecks] = useState<Record<string, { status: string }> | null>(null)

  useEffect(() => {
    api
      .health()
      .then((h) => setChecks(h.checks))
      .catch(() => setChecks(null))
  }, [link])

  const state: AssistantState = link === 'offline' ? 'error' : 'idle'

  return (
    <div className="mx-auto flex max-w-3xl flex-col items-center pt-6 text-center md:pt-12">
      <Orb state={state} />
      <h1 className="mt-6 font-display text-2xl font-light md:text-3xl">
        {greeting()}, {user?.username}.
      </h1>
      <p className="mt-2 text-mist">
        {link === 'offline'
          ? 'I’ve lost my connection to the server. Reconnecting…'
          : STATE_LABEL[state] + '. Conversation arrives in Phase 2, voice in Phase 4.'}
      </p>

      <section aria-label="System status" className="glass mt-10 w-full rounded-2xl p-5 text-left">
        <h2 className="mb-3 text-xs uppercase tracking-wider text-mist">System status</h2>
        <ul className="grid gap-2 text-sm sm:grid-cols-3">
          <Status label="Realtime link" ok={link === 'online'} value={link} />
          <Status
            label="Database"
            ok={checks?.database?.status === 'ok'}
            value={checks?.database?.status ?? 'unknown'}
          />
          <Status
            label="Vector memory store"
            ok={checks?.pgvector?.status === 'ok'}
            value={checks?.pgvector?.status ?? 'unknown'}
          />
        </ul>
        <p className="mt-4 text-xs text-mist/80">
          AI providers (Claude, Gemini), voice and wake word are not connected yet. They will show
          here once configured with your API keys and verified.
        </p>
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
