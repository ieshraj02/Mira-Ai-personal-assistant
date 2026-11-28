import { useEffect, useState } from 'react'
import { buttonCls, Card, ghostCls, inputCls, Pill, Slider } from '../components/ui'
import { ApiError } from '../lib/api'
import {
  endpoints,
  PROVIDER_LABEL,
  type KeyInfo,
  type KeyProvider,
  type Persona,
  type Settings,
  type VaultStatus,
  type WakeModels,
} from '../lib/endpoints'
import { useSession } from '../lib/session'
import { VoicePicker } from './VoicePicker'

const KEY_INFO: Record<KeyProvider, { purpose: string; url: string; placeholder: string }> = {
  gemini: {
    purpose: 'Conversation, live web answers with sources, memory search, voices. Enough on its own.',
    url: 'https://aistudio.google.com/apikey',
    placeholder: 'AIza…',
  },
  anthropic: {
    purpose: 'Optional. Deeper reasoning, coding, planning, research synthesis and computer tasks.',
    url: 'https://console.anthropic.com/settings/keys',
    placeholder: 'sk-ant-…',
  },
  openai: {
    purpose: 'Optional. Cloud voices, speech recognition and memory embeddings.',
    url: 'https://platform.openai.com/api-keys',
    placeholder: 'sk-…',
  },
  elevenlabs: {
    purpose: 'Optional. ElevenLabs voices, including custom voices you own.',
    url: 'https://elevenlabs.io/app/settings/api-keys',
    placeholder: 'xi-…',
  },
}

export function SettingsPage() {
  const { settings, saveSettings, capabilities, reloadCapabilities } = useSession()
  const [keys, setKeys] = useState<KeyInfo[]>([])
  useEffect(() => {
    endpoints.keys().then(setKeys).catch(() => {})
  }, [])
  const refreshKeys = async () => {
    setKeys(await endpoints.keys())
    await reloadCapabilities()
  }

  if (!settings) return <p className="text-mist">Loading…</p>

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <h1 className="font-display text-2xl font-light">Settings</h1>
      <AssistantBox settings={settings} save={saveSettings} />
      <Card
        title="AI provider keys"
        description="Each person uses their own keys. They're encrypted on the server and never shown again in full."
      >
        <div className="space-y-3">
          {(['gemini', 'anthropic', 'openai', 'elevenlabs'] as KeyProvider[]).map((p) => (
            <KeyRow key={p} provider={p} info={keys.find((k) => k.provider === p)} onChange={refreshKeys} />
          ))}
        </div>
      </Card>
      <Card title="What works with your keys">
        <ul className="space-y-2 text-sm">
          {capabilities.map((c) => (
            <li key={c.id} className="flex items-start gap-3">
              <Pill ok={c.available}>{c.available ? 'On' : 'Off'}</Pill>
              <div>
                <div>{c.label}</div>
                {c.reason && <div className="text-xs text-mist">{c.reason}</div>}
              </div>
            </li>
          ))}
        </ul>
      </Card>
      <WakeCard settings={settings} save={saveSettings} />
      <PersonalityCard settings={settings} save={saveSettings} />
      <Card title="Memory and privacy">
        <label className="flex items-center gap-3 text-sm">
          <input
            type="checkbox"
            checked={settings.privacy.memory_enabled}
            onChange={(e) =>
              void saveSettings({ privacy: { ...settings.privacy, memory_enabled: e.target.checked } })
            }
          />
          Let {settings.assistant_name} remember useful things between conversations
        </label>
        <label className="mt-2 flex items-center gap-3 text-sm">
          <input
            type="checkbox"
            checked={settings.privacy.confirm_memories}
            onChange={(e) =>
              void saveSettings({ privacy: { ...settings.privacy, confirm_memories: e.target.checked } })
            }
          />
          Ask me before saving a new memory
        </label>
        <label className="mt-2 flex items-center gap-3 text-sm">
          <input
            type="checkbox"
            checked={settings.privacy.confirm_all_actions}
            onChange={(e) =>
              void saveSettings({
                privacy: { ...settings.privacy, confirm_all_actions: e.target.checked },
              })
            }
          />
          In tasks, also ask before opening apps or links and saving memories (file changes always ask)
        </label>
        <VaultSettings settings={settings} save={saveSettings} />
      </Card>
    </div>
  )
}

function AssistantBox({
  settings,
  save,
}: {
  settings: Settings
  save: (p: Partial<Settings>) => Promise<Settings>
}) {
  const [name, setName] = useState(settings.assistant_name)
  const [err, setErr] = useState<string | null>(null)
  const [saved, setSaved] = useState(false)
  async function saveName() {
    setErr(null)
    try {
      await save({ assistant_name: name })
      setSaved(true)
      setTimeout(() => setSaved(false), 1500)
    } catch (e) {
      setErr(e instanceof ApiError ? (e.fieldErrors[0]?.message ?? e.message) : 'Could not save.')
    }
  }
  return (
    <Card
      title="Your assistant"
      description="Name, voice and gender. Applies to every model and every device you sign in on."
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <label className="block space-y-1.5">
          <span className="text-xs uppercase tracking-wider text-mist">Name</span>
          <div className="flex gap-2">
            <input
              value={name}
              maxLength={40}
              onChange={(e) => setName(e.target.value)}
              className={inputCls}
            />
            <button type="button" className={ghostCls} onClick={saveName} disabled={name === settings.assistant_name}>
              {saved ? 'Saved' : 'Save'}
            </button>
          </div>
          {err && <span className="text-xs text-danger">{err}</span>}
          <span className="block text-xs text-mist/70">
            To wake it by this name, add a custom wake-word model below (free to train).
          </span>
        </label>
        <label className="block space-y-1.5">
          <span className="text-xs uppercase tracking-wider text-mist">Gender / pronouns</span>
          <select
            value={settings.persona.gender}
            onChange={(e) => {
              const g = e.target.value as Persona['gender']
              void save({ persona: { ...settings.persona, gender: g }, voice: { ...settings.voice, gender: g } })
            }}
            className={inputCls}
          >
            <option value="feminine">Feminine (she/her)</option>
            <option value="masculine">Masculine (he/him)</option>
            <option value="neutral">Neutral (they/them)</option>
          </select>
          <span className="block text-xs text-mist/70">Also filters the voice list below.</span>
        </label>
      </div>
      <div className="mt-5 border-t border-line pt-4">
        <VoicePicker settings={settings} save={save} />
      </div>
    </Card>
  )
}

function KeyRow({
  provider,
  info,
  onChange,
}: {
  provider: KeyProvider
  info?: KeyInfo
  onChange: () => Promise<void>
}) {
  const [value, setValue] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const meta = KEY_INFO[provider]

  async function run(fn: () => Promise<unknown>) {
    setBusy(true)
    setErr(null)
    try {
      await fn()
      setValue('')
      await onChange()
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : 'Request failed.')
    } finally {
      setBusy(false)
    }
  }

  const state = info?.verification ?? 'none'
  return (
    <div className="rounded-xl border border-line p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="font-medium">{PROVIDER_LABEL[provider]}</span>
          {info?.configured && <span className="font-mono text-xs text-mist">…{info.key_hint}</span>}
          {state === 'verified' && <Pill ok>Verified</Pill>}
          {state === 'failed' && <Pill ok={false}>Not verified</Pill>}
          {state === 'unverified' && <Pill ok={null}>Unverified</Pill>}
        </div>
        <a href={meta.url} target="_blank" rel="noreferrer noopener" className="text-xs text-cyan underline">
          Get a key
        </a>
      </div>
      <p className="mt-1 text-xs text-mist">{meta.purpose}</p>
      {info?.last_error && <p className="mt-1 text-xs text-danger">{info.last_error}</p>}
      <form
        className="mt-2 flex gap-2"
        onSubmit={(e) => {
          e.preventDefault()
          if (value.trim()) void run(() => endpoints.saveKey(provider, value.trim()))
        }}
      >
        <input
          type="password"
          autoComplete="off"
          placeholder={info?.configured ? 'Replace key…' : meta.placeholder}
          value={value}
          onChange={(e) => setValue(e.target.value)}
          className={inputCls}
          aria-label={`${PROVIDER_LABEL[provider]} API key`}
        />
        <button type="submit" disabled={busy || !value.trim()} className={buttonCls}>
          {busy ? 'Checking…' : 'Save'}
        </button>
        {info?.configured && (
          <button type="button" className={ghostCls} disabled={busy} onClick={() => run(() => endpoints.verifyKey(provider))}>
            Re-check
          </button>
        )}
        {info?.configured && (
          <button
            type="button"
            className={ghostCls}
            disabled={busy}
            onClick={() => run(() => endpoints.deleteKey(provider))}
          >
            Remove
          </button>
        )}
      </form>
      {err && <p className="mt-1 text-xs text-danger">{err}</p>}
    </div>
  )
}

function PersonalityCard({
  settings,
  save,
}: {
  settings: Settings
  save: (p: Partial<Settings>) => Promise<Settings>
}) {
  const [p, setP] = useState(settings.persona)
  const [dirty, setDirty] = useState(false)
  const upd = (patch: Partial<Persona>) => {
    setP({ ...p, ...patch })
    setDirty(true)
  }
  return (
    <Card
      title="Personality"
      description={`How ${settings.assistant_name} talks. Applied the same way whichever AI model answers.`}
      aside={
        <button
          type="button"
          className={buttonCls}
          disabled={!dirty}
          onClick={async () => {
            await save({ persona: p })
            setDirty(false)
          }}
        >
          Save
        </button>
      }
    >
      <div className="grid gap-5 sm:grid-cols-2">
        <Slider label="Humour" value={p.humour} onChange={(v) => upd({ humour: v })} low="Serious" high="Playful" />
        <Slider label="Sarcasm" value={p.sarcasm} onChange={(v) => upd({ sarcasm: v })} low="None" high="Plenty" />
        <Slider label="Formality" value={p.formality} onChange={(v) => upd({ formality: v })} low="Casual" high="Formal" />
        <Slider label="Friendliness" value={p.friendliness} onChange={(v) => upd({ friendliness: v })} low="Cool" high="Warm" />
        <Slider label="Assertiveness" value={p.assertiveness} onChange={(v) => upd({ assertiveness: v })} low="Gentle" high="Decisive" />
        <label className="block">
          <span className="text-sm">Response length</span>
          <select
            value={p.response_length}
            onChange={(e) => upd({ response_length: e.target.value as Persona['response_length'] })}
            className={`${inputCls} mt-1`}
          >
            <option value="brief">Brief</option>
            <option value="balanced">Balanced</option>
            <option value="detailed">Detailed</option>
          </select>
        </label>
      </div>
      <label className="mt-4 block">
        <span className="text-sm">Style notes</span>
        <textarea
          value={p.style_notes}
          maxLength={400}
          rows={2}
          onChange={(e) => upd({ style_notes: e.target.value })}
          placeholder="e.g. British spelling, no emoji, call me Captain"
          className={`${inputCls} mt-1`}
        />
      </label>
    </Card>
  )
}

function WakeCard({
  settings,
  save,
}: {
  settings: Settings
  save: (p: Partial<Settings>) => Promise<Settings>
}) {
  const { can, capabilities } = useSession()
  const [models, setModels] = useState<WakeModels | null>(null)
  const [phrase, setPhrase] = useState(`Hey ${settings.assistant_name}`)
  const [file, setFile] = useState<File | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const reload = () => endpoints.wakeModels().then(setModels).catch(() => {})
  useEffect(() => {
    void reload()
  }, [])
  const wake = settings.wake
  const ready = can('wake_word')
  const reason = capabilities.find((c) => c.id === 'wake_word')?.reason

  async function upload() {
    if (!file) return
    setErr(null)
    const form = new FormData()
    form.append('file', file)
    form.append('phrase', phrase)
    try {
      const r = await endpoints.uploadWakeModel(form)
      await save({ wake: { ...wake, model: r.id } })
      setFile(null)
      await reload()
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : 'Upload failed.')
    }
  }

  return (
    <Card
      title="Wake word"
      description="Free and private: openWakeWord listens on this device, and nothing is sent until it hears the phrase."
    >
      {!ready && <p className="mb-3 text-sm text-amber-300">Not available yet. {reason}</p>}
      <label className="flex items-center gap-3 text-sm">
        <input
          type="checkbox"
          checked={wake.enabled}
          onChange={(e) => void save({ wake: { ...wake, enabled: e.target.checked } })}
        />
        Hands-free: listen for the wake word while this app is open, and keep listening after each answer
      </label>
      <div className="mt-4 grid gap-4 sm:grid-cols-2">
        <label className="block space-y-1.5">
          <span className="text-xs uppercase tracking-wider text-mist">Wake phrase</span>
          <select
            className={inputCls}
            value={wake.model}
            onChange={(e) => void save({ wake: { ...wake, model: e.target.value } })}
          >
            {models?.custom.map((m) => (
              <option key={m.id} value={m.id}>
                {m.phrase} (custom)
              </option>
            ))}
            {models?.builtin.map((m) => (
              <option key={m.id} value={m.id} disabled={!m.available}>
                {m.phrase}
                {m.available ? '' : ' (not installed)'}
              </option>
            ))}
          </select>
        </label>
        <label className="block space-y-1.5">
          <span className="text-xs uppercase tracking-wider text-mist">
            Sensitivity ({Math.round((1 - wake.threshold) * 100)}%)
          </span>
          <input
            type="range"
            min={0.2}
            max={0.8}
            step={0.05}
            value={1 - wake.threshold}
            onChange={(e) =>
              void save({ wake: { ...wake, threshold: Math.round((1 - Number(e.target.value)) * 100) / 100 } })
            }
            className="w-full accent-cyan"
          />
          <span className="block text-xs text-mist/70">Higher wakes more easily but may trigger by mistake.</span>
        </label>
      </div>
      <div className="mt-5 border-t border-line pt-4">
        <p className="text-sm">Use your assistant's own name</p>
        <p className="mt-1 text-xs text-mist">
          Train a free custom model for a phrase like "{phrase}" with{' '}
          <a
            className="text-cyan underline"
            href="https://github.com/dscripka/openWakeWord#training-new-models"
            target="_blank"
            rel="noreferrer noopener"
          >
            openWakeWord's training notebook
          </a>
          , then upload the .onnx file here. {models?.license_note}
        </p>
        <div className="mt-3 flex flex-wrap gap-2">
          <input className={`${inputCls} max-w-48`} value={phrase} maxLength={60} onChange={(e) => setPhrase(e.target.value)} />
          <input
            type="file"
            accept=".onnx"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            className="text-sm text-mist"
            aria-label="Wake-word model file"
          />
          <button type="button" className={ghostCls} disabled={!file} onClick={() => void upload()}>
            Upload
          </button>
        </div>
        {err && <p className="mt-1 text-xs text-danger">{err}</p>}
        {models?.custom.length ? (
          <ul className="mt-3 space-y-1 text-sm">
            {models.custom.map((m) => (
              <li key={m.id} className="flex items-center justify-between">
                {m.phrase}
                <button
                  type="button"
                  className="text-xs text-mist hover:text-danger"
                  onClick={async () => {
                    await endpoints.deleteWakeModel(m.id)
                    if (wake.model === m.id) await save({ wake: { ...wake, model: 'hey_jarvis' } })
                    await reload()
                  }}
                >
                  Remove
                </button>
              </li>
            ))}
          </ul>
        ) : null}
      </div>
    </Card>
  )
}

function VaultSettings({
  settings,
  save,
}: {
  settings: Settings
  save: (p: Partial<Settings>) => Promise<Settings>
}) {
  const [path, setPath] = useState(settings.privacy.vault_path ?? '')
  const [status, setStatus] = useState<VaultStatus | null>(null)
  const [err, setErr] = useState<string | null>(null)
  useEffect(() => {
    endpoints.vaultStatus().then(setStatus).catch(() => {})
  }, [settings.privacy.vault_enabled, settings.privacy.vault_path])

  async function apply(enabled: boolean) {
    setErr(null)
    try {
      await save({ privacy: { ...settings.privacy, vault_enabled: enabled, vault_path: path.trim() || null } })
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : 'Could not save.')
    }
  }

  return (
    <div className="mt-5 border-t border-line pt-4">
      <label className="flex items-center gap-3 text-sm">
        <input
          type="checkbox"
          checked={settings.privacy.vault_enabled}
          onChange={(e) => void apply(e.target.checked)}
        />
        Also keep memories as notes in an Obsidian vault
      </label>
      <p className="mt-1 text-xs text-mist">
        Each memory becomes a Markdown note in a "MIRA Memory" folder. Edit, add or delete notes in
        Obsidian (free) and {settings.assistant_name} picks up the change; changes here are written back.
        The vault must be in a folder on the MIRA server that the admin allows.
      </p>
      <div className="mt-2 flex gap-2">
        <input
          className={inputCls}
          placeholder={status?.roots[0] ? `Default: a folder in ${status.roots[0]}` : 'Vault folder'}
          value={path}
          onChange={(e) => setPath(e.target.value)}
          aria-label="Vault folder"
        />
        <button type="button" className={ghostCls} onClick={() => void apply(settings.privacy.vault_enabled)}>
          Save
        </button>
      </div>
      {err && <p className="mt-1 text-xs text-danger">{err}</p>}
      {status?.enabled && status.path && (
        <p className="mt-1 text-xs text-mist">
          Syncing with <span className="font-mono">{status.path}</span>
          {status.status?.ok === false && <span className="text-danger"> · {status.status.error}</span>}
        </p>
      )}
    </div>
  )
}
