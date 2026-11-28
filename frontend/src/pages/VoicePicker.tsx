/** Choose how the assistant sounds and listens. Lists only voices the provider really has. */
import { useEffect, useMemo, useState } from 'react'
import { ghostCls, inputCls } from '../components/ui'
import { ApiError } from '../lib/api'
import {
  endpoints,
  type Settings,
  type VoiceCatalog,
  type VoiceInfo,
  type VoicePackInfo,
  type VoicePrefs,
} from '../lib/endpoints'
import { useSession } from '../lib/session'
import { browserVoices, BrowserTts, ServerTts } from '../lib/voice/engines'
import { listAudioDevices } from '../lib/voice/vad'

type Tab = VoicePrefs['provider']

const TABS: { id: Tab; label: string; free?: boolean }[] = [
  { id: 'auto', label: 'Automatic', free: true },
  { id: 'browser', label: 'This device', free: true },
  { id: 'local', label: 'Local (Piper)', free: true },
  { id: 'gemini', label: 'Gemini' },
  { id: 'openai', label: 'OpenAI' },
  { id: 'elevenlabs', label: 'ElevenLabs' },
  { id: 'pack', label: 'Imported' },
]

export function VoicePicker({
  settings,
  save,
}: {
  settings: Settings
  save: (p: Partial<Settings>) => Promise<Settings>
}) {
  const { can } = useSession()
  const v = settings.voice
  const [tab, setTab] = useState<Tab>(v.provider)
  const [catalog, setCatalog] = useState<VoiceCatalog | null>(null)
  const [device, setDevice] = useState<VoiceInfo[]>([])
  const [devices, setDevices] = useState<{ inputs: MediaDeviceInfo[]; outputs: MediaDeviceInfo[] }>({
    inputs: [],
    outputs: [],
  })
  const [onlyGender, setOnlyGender] = useState(true)
  const [previewing, setPreviewing] = useState<string | null>(null)
  const [err, setErr] = useState<string | null>(null)

  const reload = () => endpoints.voices().then(setCatalog).catch(() => {})
  useEffect(() => {
    void reload()
    void browserVoices().then((vs) =>
      setDevice(vs.map((x) => ({ ...x, description: x.gender === 'unknown' ? null : 'gender guessed from name' }))),
    )
    if (typeof navigator.mediaDevices?.enumerateDevices === 'function') void listAudioDevices().then(setDevices).catch(() => {})
  }, [])

  const update = (patch: Partial<VoicePrefs>) => save({ voice: { ...v, ...patch } })

  const info = tab === 'browser' || tab === 'auto' ? null : catalog?.providers[tab]
  const voices = useMemo(() => {
    const all = tab === 'auto' ? [] : tab === 'browser' ? device : (info?.voices ?? [])
    if (!onlyGender) return all
    // Voices the provider doesn't label stay visible: hiding them would hide most of the list.
    return all.filter((x) => x.gender === 'unknown' || x.gender === v.gender)
  }, [tab, device, info, onlyGender, v.gender])

  async function preview(voice: VoiceInfo) {
    setErr(null)
    setPreviewing(voice.id)
    const prefs: VoicePrefs = { ...v, provider: tab, voice_id: voice.id }
    try {
      const engine = tab === 'browser' ? new BrowserTts() : new ServerTts()
      await engine.speak(`Hi, I'm ${settings.assistant_name}. This is how I sound.`, prefs)
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : 'Preview failed.')
    } finally {
      setPreviewing(null)
    }
  }

  const styled = tab === 'openai' || tab === 'gemini'
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-1" role="tablist" aria-label="Voice provider">
        {TABS.map((t) => (
          <button
            key={t.id}
            role="tab"
            aria-selected={tab === t.id}
            type="button"
            onClick={() => setTab(t.id)}
            className={`rounded-lg px-3 py-1.5 text-sm ${
              tab === t.id ? 'bg-cyan/15 text-cyan' : 'text-frost/80 hover:bg-white/5'
            }`}
          >
            {t.label}
            {t.free && <span className="ml-1 text-[10px] uppercase text-ok">free</span>}
            {v.provider === t.id && <span className="ml-1 text-[10px] text-mist">· in use</span>}
          </button>
        ))}
      </div>

      {info?.unavailable && <p className="text-sm text-amber-300">{info.unavailable}</p>}
      {info?.note && <p className="text-xs text-mist">{info.note}</p>}
      {tab === 'auto' && (
        <div className="space-y-2 text-sm">
          <p className="text-xs text-mist">
            Free and needs no API key. Uses the natural-sounding Piper voice on your MIRA server
            {can('local_speech') ? ' (ready)' : ' once it has downloaded'}, and this device's own
            voices until then.
          </p>
          {v.provider !== 'auto' && (
            <button type="button" className={ghostCls} onClick={() => void update({ provider: 'auto', voice_id: null })}>
              Use automatic
            </button>
          )}
        </div>
      )}
      {tab === 'browser' && (
        <p className="text-xs text-mist">
          Voices built into this device's browser or operating system. They vary per device.
        </p>
      )}

      <label className="flex items-center gap-2 text-xs text-mist">
        <input type="checkbox" checked={onlyGender} onChange={(e) => setOnlyGender(e.target.checked)} />
        Prefer {v.gender} voices (unlabelled voices are always shown)
      </label>

      <ul className="max-h-72 space-y-1 overflow-y-auto pr-1">
        {voices.map((voice) => {
          const selected = v.provider === tab && v.voice_id === voice.id
          return (
            <li
              key={voice.id}
              className={`flex items-center justify-between gap-2 rounded-lg border px-3 py-2 text-sm ${
                selected ? 'border-cyan bg-cyan/5' : 'border-line'
              }`}
            >
              <div className="min-w-0">
                <div className="truncate">{voice.label}</div>
                <div className="text-xs text-mist">
                  {voice.gender === 'unknown' ? 'gender not labelled' : voice.gender}
                  {voice.description ? ` · ${voice.description}` : ''}
                </div>
              </div>
              <div className="flex shrink-0 gap-2">
                <button type="button" className={ghostCls} onClick={() => void preview(voice)} disabled={!!previewing}>
                  {previewing === voice.id ? 'Playing…' : 'Preview'}
                </button>
                <button
                  type="button"
                  className={ghostCls}
                  disabled={selected}
                  onClick={() => void update({ provider: tab, voice_id: voice.id })}
                >
                  {selected ? 'Selected' : 'Use'}
                </button>
              </div>
            </li>
          )
        })}
        {!voices.length && !info?.unavailable && (
          <li className="text-sm text-mist">No voices available here yet.</li>
        )}
      </ul>
      {err && <p className="text-xs text-danger">{err}</p>}

      {tab === 'pack' && <PackImport onDone={reload} />}

      <div className="grid gap-4 sm:grid-cols-2">
        <label className="block">
          <span className="text-sm">Speed ({v.speed.toFixed(2)}×)</span>
          <input
            type="range"
            min={0.5}
            max={2}
            step={0.05}
            value={v.speed}
            onChange={(e) => void update({ speed: Number(e.target.value) })}
            className="w-full accent-cyan"
          />
        </label>
        <label className="block">
          <span className="text-sm">Speaking style</span>
          <select
            className={`${inputCls} mt-1`}
            value={v.style ?? ''}
            disabled={!styled}
            onChange={(e) => void update({ style: e.target.value || null })}
          >
            <option value="">Default</option>
            {catalog?.styles.map((s) => (
              <option key={s.id} value={s.id}>
                {s.label}
              </option>
            ))}
          </select>
          {!styled && <span className="text-xs text-mist">Styles work with Gemini and OpenAI voices.</span>}
        </label>
        <label className="block">
          <span className="text-sm">Speech recognition</span>
          <select
            className={`${inputCls} mt-1`}
            value={v.stt_provider}
            onChange={(e) => void update({ stt_provider: e.target.value as VoicePrefs['stt_provider'] })}
          >
            <option value="auto">Automatic (free options first)</option>
            <option value="browser">This device's browser</option>
            <option value="local" disabled={!can('local_listening')}>
              Local faster-whisper (free){can('local_listening') ? '' : ' · not set up'}
            </option>
            <option value="openai" disabled={!can('cloud_voice')}>
              OpenAI
            </option>
            <option value="gemini" disabled={!can('cloud_voice')}>
              Gemini
            </option>
          </select>
        </label>
        <label className="flex items-center gap-2 self-end pb-2 text-sm">
          <input
            type="checkbox"
            checked={v.auto_speak}
            onChange={(e) => void update({ auto_speak: e.target.checked })}
          />
          Speak replies aloud
        </label>
        <label className="block">
          <span className="text-sm">Microphone</span>
          <select
            className={`${inputCls} mt-1`}
            value={v.input_device ?? ''}
            onChange={(e) => void update({ input_device: e.target.value || null })}
          >
            <option value="">System default</option>
            {devices.inputs.map((d) => (
              <option key={d.deviceId} value={d.deviceId}>
                {d.label || 'Microphone'}
              </option>
            ))}
          </select>
        </label>
        <label className="block">
          <span className="text-sm">Speaker</span>
          <select
            className={`${inputCls} mt-1`}
            value={v.output_device ?? ''}
            onChange={(e) => void update({ output_device: e.target.value || null })}
          >
            <option value="">System default</option>
            {devices.outputs.map((d) => (
              <option key={d.deviceId} value={d.deviceId}>
                {d.label || 'Speaker'}
              </option>
            ))}
          </select>
        </label>
      </div>
    </div>
  )
}

function PackImport({ onDone }: { onDone: () => Promise<unknown> | void }) {
  const [packs, setPacks] = useState<VoicePackInfo[]>([])
  const [file, setFile] = useState<File | null>(null)
  const [realPerson, setRealPerson] = useState(false)
  const [consent, setConsent] = useState(false)
  const [speaker, setSpeaker] = useState('')
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const reload = () => endpoints.packs().then(setPacks).catch(() => {})
  useEffect(() => {
    void reload()
  }, [])

  async function upload() {
    if (!file) return
    setBusy(true)
    setErr(null)
    const form = new FormData()
    form.append('file', file)
    if (realPerson) {
      form.append('consent_confirmed', String(consent))
      form.append('consent_speaker', speaker)
    }
    try {
      await endpoints.uploadPack(form)
      setFile(null)
      setConsent(false)
      setSpeaker('')
      await reload()
      await onDone()
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : 'Import failed.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="rounded-xl border border-line p-3 text-sm">
      <p className="font-medium">Import a voice pack</p>
      <p className="mt-1 text-xs text-mist">
        A .zip with a manifest.json (format "mira-voice-pack/1"): a Piper voice (.onnx + .onnx.json,
        runs free on the server) or a custom voice in your own ElevenLabs or OpenAI account.
      </p>
      <input
        type="file"
        accept=".zip"
        className="mt-2 text-sm text-mist"
        aria-label="Voice pack file"
        onChange={(e) => setFile(e.target.files?.[0] ?? null)}
      />
      <label className="mt-2 flex items-center gap-2">
        <input type="checkbox" checked={realPerson} onChange={(e) => setRealPerson(e.target.checked)} />
        This voice imitates a real person
      </label>
      {realPerson && (
        <div className="mt-2 space-y-2 rounded-lg bg-white/5 p-2">
          <input
            className={inputCls}
            placeholder="Whose voice is it? (full name)"
            value={speaker}
            maxLength={100}
            onChange={(e) => setSpeaker(e.target.value)}
          />
          <label className="flex items-start gap-2 text-xs">
            <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
            I confirm this person has given explicit permission for their voice to be used this way.
            This confirmation is recorded.
          </label>
        </div>
      )}
      <button
        type="button"
        className={`${ghostCls} mt-2`}
        disabled={!file || busy || (realPerson && (!consent || !speaker.trim()))}
        onClick={() => void upload()}
      >
        {busy ? 'Importing…' : 'Import'}
      </button>
      {err && <p className="mt-1 text-xs text-danger">{err}</p>}
      {packs.length > 0 && (
        <ul className="mt-3 space-y-1">
          {packs.map((p) => (
            <li key={p.id} className="flex items-center justify-between text-xs">
              <span>
                {p.name} · {p.engine}
                {p.real_person && ' · real person (consent recorded)'}
              </span>
              <button
                type="button"
                className="text-mist hover:text-danger"
                onClick={async () => {
                  await endpoints.deletePack(p.id)
                  await reload()
                  await onDone()
                }}
              >
                Remove
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
