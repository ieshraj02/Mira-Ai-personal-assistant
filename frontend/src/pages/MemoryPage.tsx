/** See, search, add, edit, approve and delete what the assistant remembers. */
import { useCallback, useEffect, useState } from 'react'
import { buttonCls, Card, ghostCls, inputCls, Pill } from '../components/ui'
import { ApiError } from '../lib/api'
import { endpoints, type MemoryCategory, type MemoryItem, type VaultStatus } from '../lib/endpoints'
import { useSession } from '../lib/session'

const CATEGORIES: { id: MemoryCategory; label: string }[] = [
  { id: 'preference', label: 'Preference' },
  { id: 'project', label: 'Project' },
  { id: 'fact', label: 'Fact' },
  { id: 'plan', label: 'Plan' },
  { id: 'command', label: 'Command' },
  { id: 'style', label: 'Style' },
  { id: 'session', label: 'This session (24 h)' },
]

export function MemoryPage() {
  const { settings, rt, can } = useSession()
  const [items, setItems] = useState<MemoryItem[]>([])
  const [query, setQuery] = useState('')
  const [category, setCategory] = useState('')
  const [recall, setRecall] = useState<MemoryItem[] | null>(null)
  const [vault, setVault] = useState<VaultStatus | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [err, setErr] = useState<string | null>(null)

  const load = useCallback(async () => {
    setItems(await endpoints.memories({ q: query || undefined, category: category || undefined }))
  }, [query, category])

  useEffect(() => {
    const t = setTimeout(() => void load().catch(() => {}), 200)
    return () => clearTimeout(t)
  }, [load])
  useEffect(() => {
    endpoints.vaultStatus().then(setVault).catch(() => {})
    return rt.subscribe((ev) => {
      if (ev.type === 'sync' && ev.entity === 'memories') void load().catch(() => {})
    })
  }, [rt, load])

  async function act(fn: () => Promise<unknown>, done?: string) {
    setErr(null)
    try {
      await fn()
      if (done) setNotice(done)
      await load()
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : 'Something went wrong.')
    }
  }

  const pending = items.filter((m) => m.status === 'pending')
  const active = items.filter((m) => m.status === 'active')
  const name = settings?.assistant_name ?? 'MIRA'

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-light">Memory</h1>
          <p className="text-sm text-mist">
            What {name} remembers about you. {settings?.privacy.memory_enabled ? '' : 'Memory is turned off in Settings.'}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {vault?.enabled && (
            <button
              type="button"
              className={ghostCls}
              onClick={() =>
                void act(async () => {
                  const r = await endpoints.syncVault()
                  setNotice(
                    `Vault synced: ${r.imported} new, ${r.updated} edited, ${r.deleted_memories} removed in Obsidian; ${r.written} written.`,
                  )
                })
              }
            >
              Sync Obsidian vault
            </button>
          )}
          <button
            type="button"
            className={ghostCls}
            onClick={() =>
              void act(async () => {
                const r = await endpoints.consolidateMemories()
                setNotice(`Tidied up: ${r.merged} duplicates merged, ${r.expired} expired removed.`)
              })
            }
          >
            Tidy up
          </button>
          <button
            type="button"
            className={ghostCls}
            onClick={async () => {
              const data = await endpoints.exportMemories()
              const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }))
              const a = document.createElement('a')
              a.href = url
              a.download = 'mira-memories.json'
              a.click()
              URL.revokeObjectURL(url)
            }}
          >
            Export
          </button>
        </div>
      </div>
      {!can('memory') && (
        <p className="text-sm text-amber-300">
          Without a Gemini or OpenAI key, memory still works but matches by keywords instead of meaning.
        </p>
      )}
      {notice && <p className="text-sm text-ok">{notice}</p>}
      {err && <p className="text-sm text-danger">{err}</p>}

      {pending.length > 0 && (
        <Card title="Waiting for your OK" description={`${name} suggested remembering these. Nothing is used until you approve it.`}>
          <ul className="space-y-2">
            {pending.map((m) => (
              <li key={m.id} className="flex items-center justify-between gap-3 text-sm">
                <span>{m.content}</span>
                <span className="flex shrink-0 gap-2">
                  <button type="button" className={ghostCls} onClick={() => void act(() => endpoints.approveMemory(m.id))}>
                    Keep
                  </button>
                  <button type="button" className={ghostCls} onClick={() => void act(() => endpoints.deleteMemory(m.id))}>
                    Discard
                  </button>
                </span>
              </li>
            ))}
          </ul>
        </Card>
      )}

      <AddMemory onAdd={(m) => act(() => endpoints.addMemory(m), 'Saved.')} />

      <Card title="Everything remembered">
        <div className="mb-3 flex flex-wrap gap-2">
          <input
            className={`${inputCls} flex-1`}
            placeholder="Search memories…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            aria-label="Search memories"
          />
          <select className={`${inputCls} w-auto`} value={category} onChange={(e) => setCategory(e.target.value)} aria-label="Category">
            <option value="">All kinds</option>
            {CATEGORIES.map((c) => (
              <option key={c.id} value={c.id}>
                {c.label}
              </option>
            ))}
          </select>
          <button
            type="button"
            className={ghostCls}
            disabled={query.trim().length < 2}
            title="Shows what the assistant would recall for this question"
            onClick={() => void endpoints.searchMemories(query).then(setRecall)}
          >
            What would it recall?
          </button>
        </div>
        {recall && (
          <div className="mb-4 rounded-lg bg-white/5 p-3 text-sm">
            <div className="mb-1 flex justify-between text-xs text-mist">
              <span>For "{query}", {name} would use:</span>
              <button type="button" onClick={() => setRecall(null)}>
                Close
              </button>
            </div>
            {recall.length ? (
              <ol className="list-decimal pl-5">
                {recall.map((m) => (
                  <li key={m.id}>{m.content}</li>
                ))}
              </ol>
            ) : (
              <p className="text-mist">Nothing relevant.</p>
            )}
          </div>
        )}
        <ul className="space-y-2">
          {active.map((m) => (
            <MemoryRow key={m.id} m={m} act={act} />
          ))}
          {!active.length && <li className="text-sm text-mist">Nothing here yet.</li>}
        </ul>
        <div className="mt-6 border-t border-line pt-4">
          <button
            type="button"
            className="text-sm text-danger hover:underline"
            onClick={() => {
              if (window.confirm(`Delete everything ${name} remembers? This can't be undone.`)) {
                void act(() => endpoints.deleteAllMemories(), 'All memories deleted.')
              }
            }}
          >
            Delete all memories
          </button>
        </div>
      </Card>
    </div>
  )
}

function AddMemory({ onAdd }: { onAdd: (m: { content: string; category: MemoryCategory }) => Promise<void> }) {
  const [content, setContent] = useState('')
  const [category, setCategory] = useState<MemoryCategory>('fact')
  return (
    <form
      className="glass flex flex-wrap gap-2 rounded-2xl p-4"
      onSubmit={async (e) => {
        e.preventDefault()
        if (content.trim().length < 2) return
        await onAdd({ content: content.trim(), category })
        setContent('')
      }}
    >
      <input
        className={`${inputCls} flex-1`}
        placeholder="Add something to remember, e.g. I prefer metric units"
        value={content}
        maxLength={1000}
        onChange={(e) => setContent(e.target.value)}
        aria-label="New memory"
      />
      <select className={`${inputCls} w-auto`} value={category} onChange={(e) => setCategory(e.target.value as MemoryCategory)} aria-label="New memory category">
        {CATEGORIES.map((c) => (
          <option key={c.id} value={c.id}>
            {c.label}
          </option>
        ))}
      </select>
      <button type="submit" className={buttonCls} disabled={content.trim().length < 2}>
        Remember
      </button>
    </form>
  )
}

function MemoryRow({ m, act }: { m: MemoryItem; act: (fn: () => Promise<unknown>) => Promise<void> }) {
  const [editing, setEditing] = useState(false)
  const [text, setText] = useState(m.content)
  const [importance, setImportance] = useState(m.importance)
  return (
    <li className="rounded-lg border border-line p-3 text-sm">
      {editing ? (
        <div className="space-y-2">
          <textarea className={inputCls} rows={2} value={text} maxLength={1000} onChange={(e) => setText(e.target.value)} />
          <label className="flex items-center gap-2 text-xs text-mist">
            Importance
            <input type="range" min={0} max={1} step={0.05} value={importance} onChange={(e) => setImportance(Number(e.target.value))} className="accent-cyan" />
          </label>
          <div className="flex gap-2">
            <button
              type="button"
              className={ghostCls}
              onClick={async () => {
                await act(() => endpoints.editMemory(m.id, { content: text, importance }))
                setEditing(false)
              }}
            >
              Save
            </button>
            <button type="button" className={ghostCls} onClick={() => setEditing(false)}>
              Cancel
            </button>
          </div>
        </div>
      ) : (
        <div className="flex items-start justify-between gap-3">
          <div>
            <div>{m.content}</div>
            <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-mist">
              <Pill ok={null}>{m.category}</Pill>
              <span>importance {Math.round(m.importance * 100)}%</span>
              <span>· {m.source === 'explicit' ? 'you asked' : m.source === 'extracted' ? 'learned in chat' : m.source}</span>
              {m.expires_at && <span>· until {new Date(m.expires_at).toLocaleDateString()}</span>}
              <span>· updated {new Date(m.updated_at).toLocaleDateString()}</span>
            </div>
          </div>
          <span className="flex shrink-0 gap-2">
            <button type="button" className="text-xs text-mist hover:text-cyan" onClick={() => setEditing(true)}>
              Edit
            </button>
            <button type="button" className="text-xs text-mist hover:text-danger" onClick={() => void act(() => endpoints.deleteMemory(m.id))}>
              Delete
            </button>
          </span>
        </div>
      )}
    </li>
  )
}
