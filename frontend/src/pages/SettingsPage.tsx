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
  picovoice: {
    purpose: 'Optional. On-device wake word ("Hey MIRA"). Checked on your device, not the server.',
    url: 'https://console.picovoice.ai/',
    placeholder: 'Picovoice AccessKey',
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
          {(['gemini', 'anthropic', 'openai', 'elevenlabs', 'picovoice'] as KeyProvider[]).map((p) => (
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
      <PersonalityCard settings={settings} save={saveSettings} />
      <Card title="Privacy">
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
            A custom wake phrase for a new name needs a matching wake-word file (see Voice).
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
          {state === 'not_applicable' && <Pill ok={null}>Saved</Pill>}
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
        {info?.configured && provider !== 'picovoice' && (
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
