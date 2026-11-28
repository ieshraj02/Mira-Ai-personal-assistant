/**
 * Voice conversation manager: microphone, speech-to-text, streamed text-to-speech, end-of-speech
 * detection, interruptions (barge-in) and hands-free follow-ups. Wake-word engines call
 * `wake()`; chat pages subscribe to utterances and feed response text back for speaking.
 */
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react'
import type { VoicePrefs } from '../endpoints'
import { useSession } from '../session'
import {
  BrowserTts,
  ServerTts,
  browserStt,
  browserSttAvailable,
  browserTtsAvailable,
  serverStt,
  type SttSession,
  type TtsEngine,
} from './engines'
import { SentenceChunker } from './sentences'
import { openMic, Vad } from './vad'

export type VoiceState = 'idle' | 'listening' | 'processing' | 'speaking' | 'error'

interface VoiceApi {
  state: VoiceState
  level: number
  transcript: string
  error: string | null
  unavailableReason: string | null
  handsFree: boolean
  setHandsFree: (on: boolean) => void
  startListening: () => void
  stopListening: () => void
  /** Called by a wake-word engine when the wake phrase is detected. */
  wake: () => void
  onUtterance: (fn: (text: string) => void) => () => void
  onBargeIn: (fn: () => void) => () => void
  feedText: (partial: string) => void
  finishText: (full: string) => void
  speak: (text: string, prefs?: Partial<VoicePrefs>) => Promise<void>
  abort: () => void
}

const Ctx = createContext<VoiceApi | null>(null)

type SttChoice = 'browser' | 'local' | 'openai' | 'gemini' | null

/** "auto" voice: the free Piper voice on the server when it's ready, else the device's voices. */
export function resolveVoice(prefs: VoicePrefs, localReady: boolean): VoicePrefs {
  if (prefs.provider !== 'auto') return prefs
  return localReady ? { ...prefs, provider: 'local', voice_id: null } : { ...prefs, provider: 'browser' }
}

export function VoiceProvider({ children }: { children: ReactNode }) {
  const { settings, can, saveSettings } = useSession()
  const prefs = settings?.voice
  const [state, setState] = useState<VoiceState>('idle')
  const [level, setLevel] = useState(0)
  const [transcript, setTranscript] = useState('')
  const [error, setError] = useState<string | null>(null)
  // Hands-free is a saved setting (it follows you across devices) and also turns on the wake word.
  const handsFree = settings?.wake.enabled ?? false
  const setHandsFree = useCallback(
    (on: boolean) => {
      if (!settings) return
      void saveSettings({ wake: { ...settings.wake, enabled: on } }).catch(() => {})
    },
    [settings, saveSettings],
  )

  const utterance = useRef(new Set<(t: string) => void>())
  const bargeIn = useRef(new Set<() => void>())
  const stream = useRef<MediaStream | null>(null)
  const vad = useRef<Vad | null>(null)
  const stt = useRef<(SttSession & { endOfSpeech?: () => void }) | null>(null)
  const tts = useRef<TtsEngine | null>(null)
  const chunker = useRef(new SentenceChunker())
  const queue = useRef<string[]>([])
  const playing = useRef(false)
  const finished = useRef(false)
  const stateRef = useRef<VoiceState>('idle')
  const timeout = useRef<ReturnType<typeof setTimeout> | null>(null)
  const listenRef = useRef<() => void>(() => {})

  const set = (s: VoiceState) => {
    stateRef.current = s
    setState(s)
  }

  const sttChoice: SttChoice = useMemo(() => {
    const p = prefs?.stt_provider ?? 'auto'
    if (p === 'browser') return browserSttAvailable() ? 'browser' : null
    if (p === 'local') return can('local_listening') ? 'local' : null
    if (p === 'openai' || p === 'gemini') return p
    // Automatic: free options first. The server's faster-whisper is private and works in the
    // desktop app too; the browser's engine is the fallback (Chrome sends audio to Google).
    if (can('local_listening')) return 'local'
    if (browserSttAvailable()) return 'browser'
    if (can('cloud_voice') && prefs?.provider === 'gemini') return 'gemini'
    if (can('cloud_voice')) return 'openai'
    return null
  }, [prefs, can])

  const unavailableReason =
    typeof navigator === 'undefined' || !navigator.mediaDevices
      ? 'This device has no microphone access (needs HTTPS or localhost).'
      : sttChoice === null
        ? 'Speech recognition is still getting ready: the free local recogniser downloads on ' +
          "the server's first run. You can also use Chrome or Edge, or add an OpenAI or Gemini key."
        : null

  const localReady = can('local_speech')
  const voicePrefs = useMemo(
    () => (prefs ? resolveVoice(prefs, localReady) : undefined),
    [prefs, localReady],
  )

  const ttsEngine = useCallback((): TtsEngine | null => {
    if (!voicePrefs) return null
    if (voicePrefs.provider === 'browser') return browserTtsAvailable() ? new BrowserTts() : null
    return new ServerTts()
  }, [voicePrefs])

  const releaseMic = useCallback(() => {
    vad.current?.close()
    vad.current = null
    stream.current?.getTracks().forEach((t) => t.stop())
    stream.current = null
    setLevel(0)
  }, [])

  const ensureMic = useCallback(async () => {
    if (stream.current) return stream.current
    stream.current = await openMic(prefs?.input_device)
    const v = new Vad(stream.current)
    v.onLevel = (l) => setLevel(l)
    vad.current = v
    return stream.current
  }, [prefs?.input_device])

  const stopSpeaking = useCallback(() => {
    queue.current = []
    playing.current = false
    tts.current?.stop()
    tts.current = null
    chunker.current.reset()
  }, [])

  const afterTurn = useCallback(() => {
    if (handsFree) {
      // Hands-free: keep the conversation going; listen for a follow-up.
      listenRef.current()
    } else {
      set('idle')
      releaseMic()
    }
  }, [handsFree, releaseMic])

  const playQueue = useCallback(async () => {
    if (playing.current) return
    playing.current = true
    set('speaking')
    // While speaking, the user talking interrupts (barge-in). Echo cancellation keeps the
    // assistant's own voice from triggering this on most devices.
    if (vad.current) {
      vad.current.onSpeechStart = () => {
        if (stateRef.current !== 'speaking') return
        stopSpeaking()
        bargeIn.current.forEach((fn) => fn())
        listenRef.current()
      }
      vad.current.onSpeechEnd = () => {}
    }
    while (queue.current.length) {
      const next = queue.current.shift()!
      const engine = tts.current ?? ttsEngine()
      if (!engine || !voicePrefs) break
      tts.current = engine
      try {
        await engine.speak(next, voicePrefs)
      } catch (e) {
        setError(e instanceof Error ? e.message : 'Speech playback failed.')
        queue.current = []
      }
      if (!playing.current) return
    }
    playing.current = false
    if (finished.current && stateRef.current === 'speaking') afterTurn()
  }, [ttsEngine, voicePrefs, stopSpeaking, afterTurn])

  const startListening = useCallback(async () => {
    if (unavailableReason) {
      setError(unavailableReason)
      return
    }
    setError(null)
    stopSpeaking()
    stt.current?.stop()
    setTranscript('')
    let mic: MediaStream
    try {
      mic = await ensureMic()
    } catch {
      set('error')
      setError('Microphone permission was denied or no microphone is available.')
      return
    }
    set('listening')
    const callbacks = {
      onPartial: (t: string) => setTranscript(t),
      onFinal: (t: string) => {
        if (timeout.current) clearTimeout(timeout.current)
        setTranscript(t)
        set('processing')
        finished.current = false
        chunker.current.reset()
        utterance.current.forEach((fn) => fn(t))
      },
      onError: (m: string) => {
        setError(m)
        set('error')
      },
      onEnd: () => {
        stt.current = null
        if (stateRef.current === 'listening') {
          // Nothing said: end the conversation. In hands-free mode the wake word takes over.
          set('idle')
          releaseMic()
        }
      },
    }
    if (sttChoice === 'browser') {
      stt.current = browserStt(callbacks)
    } else if (sttChoice) {
      const s = serverStt(mic, callbacks, sttChoice)
      stt.current = s
      if (vad.current) {
        vad.current.onSpeechStart = () => {
          if (timeout.current) clearTimeout(timeout.current)
        }
        vad.current.onSpeechEnd = () => s.endOfSpeech()
      }
    }
    const secs = settings?.wake.listen_timeout_s ?? 8
    if (timeout.current) clearTimeout(timeout.current)
    timeout.current = setTimeout(() => {
      if (stateRef.current === 'listening' && !transcriptRef.current) stt.current?.stop()
    }, secs * 1000)
  }, [unavailableReason, stopSpeaking, ensureMic, sttChoice, settings, handsFree, releaseMic])

  const transcriptRef = useRef('')
  useEffect(() => {
    transcriptRef.current = transcript
  }, [transcript])
  useEffect(() => {
    listenRef.current = () => void startListening()
  }, [startListening])

  const stopListening = useCallback(() => {
    if (sttChoice !== 'browser' && stt.current?.endOfSpeech) stt.current.endOfSpeech()
    else stt.current?.stop()
  }, [sttChoice])

  const abort = useCallback(() => {
    stopSpeaking()
    stt.current?.stop()
    stt.current = null
    set('idle')
    if (!handsFree) releaseMic()
  }, [stopSpeaking, handsFree, releaseMic])

  const feedText = useCallback(
    (partial: string) => {
      if (!prefs?.auto_speak) return
      const sentences = chunker.current.push(partial)
      if (sentences.length) {
        queue.current.push(...sentences)
        void playQueue()
      }
    },
    [prefs, playQueue],
  )

  const finishText = useCallback(
    (full: string) => {
      finished.current = true
      if (!prefs?.auto_speak) {
        afterTurn()
        return
      }
      queue.current.push(...chunker.current.push(full), ...chunker.current.flush())
      if (queue.current.length) void playQueue()
      else if (!playing.current) afterTurn()
    },
    [prefs, playQueue, afterTurn],
  )

  const speak = useCallback(
    async (text: string, override?: Partial<VoicePrefs>) => {
      if (!prefs) return
      const p = resolveVoice({ ...prefs, ...override }, localReady)
      const engine = p.provider === 'browser' ? new BrowserTts() : new ServerTts()
      await engine.speak(text, p)
    },
    [prefs, localReady],
  )

  useEffect(() => () => releaseMic(), [releaseMic])

  const value: VoiceApi = {
    state,
    level,
    transcript,
    error,
    unavailableReason,
    handsFree,
    setHandsFree: (on) => {
      setHandsFree(on)
      if (!on && stateRef.current === 'idle') releaseMic()
    },
    startListening: () => void startListening(),
    stopListening,
    wake: () => void startListening(),
    onUtterance: (fn) => {
      utterance.current.add(fn)
      return () => utterance.current.delete(fn)
    },
    onBargeIn: (fn) => {
      bargeIn.current.add(fn)
      return () => bargeIn.current.delete(fn)
    },
    feedText,
    finishText,
    speak,
    abort,
  }
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export function useVoice(): VoiceApi {
  const v = useContext(Ctx)
  if (!v) throw new Error('useVoice outside VoiceProvider')
  return v
}
