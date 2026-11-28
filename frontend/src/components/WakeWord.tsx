/**
 * Runs the on-device wake word while the assistant is idle, and shows that it's listening.
 * Also starts listening on the desktop app's talk hotkey.
 */
import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useSession } from '../lib/session'
import { useVoice } from '../lib/voice/VoiceProvider'
import { WakeListener } from '../lib/wake/listener'

export function WakeWord() {
  const { settings, can } = useSession()
  const voice = useVoice()
  const navigate = useNavigate()
  const [status, setStatus] = useState<'off' | 'loading' | 'listening' | 'error'>('off')
  const [error, setError] = useState<string | null>(null)
  const wakeRef = useRef(voice.wake)
  useEffect(() => {
    wakeRef.current = voice.wake
  })

  // The desktop app's talk hotkey (Ctrl+Shift+Space) arrives as a plain DOM event.
  useEffect(() => {
    const onTalk = () => {
      navigate('/conversations')
      wakeRef.current()
    }
    window.addEventListener('mira:talk', onTalk)
    return () => window.removeEventListener('mira:talk', onTalk)
  }, [navigate])

  const wake = settings?.wake
  const active = Boolean(wake?.enabled && can('wake_word') && voice.state === 'idle')
  const modelId = wake?.model ?? 'hey_jarvis'
  const threshold = wake?.threshold ?? 0.5
  const deviceId = settings?.voice.input_device ?? null

  useEffect(() => {
    if (!active) {
      setStatus('off')
      return
    }
    let listener: WakeListener | null = null
    let cancelled = false
    setStatus('loading')
    WakeListener.start({
      modelId,
      threshold,
      deviceId,
      onWake: () => {
        navigate('/conversations')
        wakeRef.current()
      },
    })
      .then((l) => {
        if (cancelled) l.stop()
        else {
          listener = l
          setStatus('listening')
          setError(null)
        }
      })
      .catch((e: unknown) => {
        if (cancelled) return
        setStatus('error')
        setError(e instanceof Error ? e.message : 'Wake word could not start.')
      })
    return () => {
      cancelled = true
      listener?.stop()
    }
  }, [active, modelId, threshold, deviceId, navigate])

  if (status === 'off') return null
  return (
    <div
      role="status"
      className="fixed right-4 bottom-4 z-40 flex items-center gap-2 rounded-full border border-white/10 bg-slate-900/90 px-3 py-1.5 text-xs text-slate-300 shadow-lg"
    >
      <span
        className={`h-2 w-2 rounded-full ${
          status === 'listening' ? 'animate-pulse bg-emerald-400' : status === 'error' ? 'bg-rose-400' : 'bg-amber-300'
        }`}
      />
      {status === 'listening' && 'Listening for the wake word (on this device)'}
      {status === 'loading' && 'Starting wake word…'}
      {status === 'error' && `Wake word off: ${error}`}
    </div>
  )
}
