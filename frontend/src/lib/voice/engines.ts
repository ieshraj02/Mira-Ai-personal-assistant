/**
 * Voice provider abstraction. Speech-to-text and text-to-speech engines are independent of
 * each other and of the reasoning provider, so any combination works.
 */
import { api } from '../api'
import type { VoicePrefs } from '../endpoints'

export interface VoiceOption {
  id: string
  label: string
  provider: VoicePrefs['provider']
  gender: 'feminine' | 'masculine' | 'neutral' | 'unknown'
  styles?: string[]
  description?: string
  preview?: boolean
}

export interface TtsEngine {
  /** Speak one chunk; resolves when finished or stopped. */
  speak(text: string, prefs: VoicePrefs): Promise<void>
  stop(): void
}

export interface SttSession {
  stop(): void
}

export interface SttCallbacks {
  onPartial: (text: string) => void
  onFinal: (text: string) => void
  onError: (message: string) => void
  onEnd: () => void
}

// ---------------------------------------------------------------------------------------------
// Browser (device) voices: Web Speech API. Works offline on most systems for TTS.

export function browserTtsAvailable() {
  return typeof window !== 'undefined' && 'speechSynthesis' in window
}

const FEMININE = /(female|woman|zira|aria|jenny|samantha|victoria|karen|moira|tessa|fiona|susan|hazel|libby|sonia|natasha|serena|allison|ava|joanna|salli|kimberly|kendra|ivy|emma|olivia|amy|google uk english female|google us english)/i
const MASCULINE = /(male|man|david|mark|guy|daniel|alex|fred|ryan|thomas|george|james|tom|oliver|arthur|google uk english male)/i

export function guessGender(name: string): VoiceOption['gender'] {
  if (/female/i.test(name)) return 'feminine'
  if (/\bmale\b/i.test(name)) return 'masculine'
  if (FEMININE.test(name)) return 'feminine'
  if (MASCULINE.test(name)) return 'masculine'
  return 'unknown'
}

export function browserVoices(): Promise<VoiceOption[]> {
  if (!browserTtsAvailable()) return Promise.resolve([])
  const map = () =>
    speechSynthesis.getVoices().map((v) => ({
      id: v.voiceURI,
      label: `${v.name} (${v.lang})${v.localService ? '' : ' · online'}`,
      provider: 'browser' as const,
      gender: guessGender(v.name),
      preview: true,
    }))
  const now = map()
  if (now.length) return Promise.resolve(now)
  return new Promise((resolve) => {
    const done = () => resolve(map())
    speechSynthesis.addEventListener('voiceschanged', done, { once: true })
    setTimeout(done, 1500)
  })
}

export class BrowserTts implements TtsEngine {
  private cancelled = false

  speak(text: string, prefs: VoicePrefs): Promise<void> {
    this.cancelled = false
    return new Promise((resolve) => {
      const u = new SpeechSynthesisUtterance(text)
      const v = speechSynthesis.getVoices().find((x) => x.voiceURI === prefs.voice_id)
      if (v) u.voice = v
      u.rate = prefs.speed
      u.onend = () => resolve()
      u.onerror = () => resolve()
      if (this.cancelled) return resolve()
      speechSynthesis.speak(u)
    })
  }

  stop() {
    this.cancelled = true
    speechSynthesis.cancel()
  }
}

// ---------------------------------------------------------------------------------------------
// Server voices: OpenAI / Gemini / ElevenLabs / imported voice packs, synthesised by the backend
// with the user's own keys. Audio plays through an <audio> element (sink selectable).

export class ServerTts implements TtsEngine {
  private audio: HTMLAudioElement | null = null
  private controller: AbortController | null = null
  private cancelled = false

  async speak(text: string, prefs: VoicePrefs): Promise<void> {
    this.cancelled = false
    this.controller = new AbortController()
    const blob = await api.blob('POST', '/voice/tts', {
      text,
      provider: prefs.provider,
      voice_id: prefs.voice_id,
      speed: prefs.speed,
      style: prefs.style,
    })
    if (this.cancelled) return
    const url = URL.createObjectURL(blob)
    const audio = new Audio(url)
    this.audio = audio
    const sink = prefs.output_device
    if (sink && 'setSinkId' in audio) {
      try {
        await (audio as HTMLAudioElement & { setSinkId(id: string): Promise<void> }).setSinkId(sink)
      } catch {
        /* device gone: fall back to default output */
      }
    }
    await new Promise<void>((resolve) => {
      audio.onended = () => resolve()
      audio.onerror = () => resolve()
      audio.onpause = () => resolve()
      audio.play().catch(() => resolve())
    })
    URL.revokeObjectURL(url)
  }

  stop() {
    this.cancelled = true
    this.controller?.abort()
    if (this.audio) {
      this.audio.pause()
      this.audio.src = ''
    }
  }
}

// ---------------------------------------------------------------------------------------------
// Speech-to-text

type SR = {
  continuous: boolean
  interimResults: boolean
  lang: string
  start(): void
  stop(): void
  abort(): void
  onresult: ((e: { resultIndex: number; results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }> }) => void) | null
  onerror: ((e: { error: string }) => void) | null
  onend: (() => void) | null
}

function speechRecognitionCtor(): (new () => SR) | null {
  const w = window as unknown as { SpeechRecognition?: new () => SR; webkitSpeechRecognition?: new () => SR }
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null
}

export function browserSttAvailable() {
  return typeof window !== 'undefined' && speechRecognitionCtor() !== null
}

/** Browser speech recognition. Note: Chrome and Edge send audio to their vendor's servers. */
export function browserStt(cb: SttCallbacks, lang = navigator.language): SttSession {
  const Ctor = speechRecognitionCtor()
  if (!Ctor) {
    cb.onError('Speech recognition is not supported in this browser.')
    cb.onEnd()
    return { stop() {} }
  }
  const rec = new Ctor()
  rec.continuous = false
  rec.interimResults = true
  rec.lang = lang
  let finalText = ''
  rec.onresult = (e) => {
    let interim = ''
    for (let i = e.resultIndex; i < e.results.length; i++) {
      const r = e.results[i]
      if (r.isFinal) finalText += r[0].transcript
      else interim += r[0].transcript
    }
    cb.onPartial((finalText + interim).trim())
  }
  rec.onerror = (e) => {
    if (e.error === 'not-allowed') cb.onError('Microphone permission was denied.')
    else if (e.error !== 'no-speech' && e.error !== 'aborted') cb.onError(`Speech recognition error: ${e.error}`)
  }
  rec.onend = () => {
    if (finalText.trim()) cb.onFinal(finalText.trim())
    cb.onEnd()
  }
  rec.start()
  return { stop: () => rec.stop() }
}

/**
 * Cloud speech recognition: records with MediaRecorder until end-of-speech (silence detected by
 * the VAD), then uploads to /voice/stt which transcribes with the user's OpenAI or Gemini key.
 */
export function serverStt(
  stream: MediaStream,
  cb: SttCallbacks,
  provider: 'local' | 'openai' | 'gemini',
): SttSession & { endOfSpeech(): void } {
  const mime = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg'].find((t) =>
    MediaRecorder.isTypeSupported(t),
  )
  const rec = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined)
  const chunks: Blob[] = []
  let aborted = false
  rec.ondataavailable = (e) => e.data.size && chunks.push(e.data)
  rec.onstop = async () => {
    if (aborted || !chunks.length) return cb.onEnd()
    cb.onPartial('…')
    try {
      const form = new FormData()
      form.append('audio', new Blob(chunks, { type: rec.mimeType }), 'speech')
      form.append('provider', provider)
      const r = await api.upload<{ text: string }>('/voice/stt', form)
      if (r.text.trim()) cb.onFinal(r.text.trim())
    } catch (e) {
      cb.onError(e instanceof Error ? e.message : 'Transcription failed.')
    } finally {
      cb.onEnd()
    }
  }
  rec.start(250)
  return {
    endOfSpeech: () => rec.state !== 'inactive' && rec.stop(),
    stop: () => {
      aborted = true
      if (rec.state !== 'inactive') rec.stop()
    },
  }
}
