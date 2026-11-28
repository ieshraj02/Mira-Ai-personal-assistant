/**
 * One switch for hands-free mode: the wake word starts a conversation, and MIRA keeps
 * listening after each answer so you can just keep talking. Also toggled from the desktop
 * app's tray menu (the `mira:handsfree` DOM event).
 */
import { useEffect, useRef } from 'react'
import { useSession } from '../lib/session'
import { useVoice } from '../lib/voice/VoiceProvider'

export function wakePhrase(model: string | undefined): string {
  const id = (model ?? 'hey_jarvis').replace(/_v\d.*$/, '')
  return id
    .split('_')
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(' ')
}

export function HandsFreeListener() {
  const voice = useVoice()
  const ref = useRef(voice)
  useEffect(() => {
    ref.current = voice
  })
  useEffect(() => {
    const onToggle = () => ref.current.setHandsFree(!ref.current.handsFree)
    window.addEventListener('mira:handsfree', onToggle)
    return () => window.removeEventListener('mira:handsfree', onToggle)
  }, [])
  return null
}

export function HandsFreeSwitch({ compact = false }: { compact?: boolean }) {
  const { settings, can } = useSession()
  const voice = useVoice()
  const on = voice.handsFree
  const wakeReady = can('wake_word')
  const phrase = wakePhrase(settings?.wake.model)
  const hint = !on
    ? 'Talk without touching anything.'
    : wakeReady
      ? `Say “${phrase}”, then just keep talking.`
      : 'Keeps listening after each answer. The wake word turns on once it has downloaded.'
  return (
    <div className={`flex items-center gap-3 ${compact ? '' : 'justify-center'}`}>
      <button
        type="button"
        role="switch"
        aria-checked={on}
        aria-label="Hands-free"
        onClick={() => voice.setHandsFree(!on)}
        className={`relative h-6 w-11 shrink-0 rounded-full transition-colors ${on ? 'bg-cyan' : 'bg-white/15'}`}
      >
        <span
          className={`absolute top-0.5 left-0.5 h-5 w-5 rounded-full bg-white transition-transform ${on ? 'translate-x-5' : ''}`}
        />
      </button>
      <div className="text-left text-sm">
        <div className="text-frost">Hands-free</div>
        {!compact && <div className="text-xs text-mist">{hint}</div>}
      </div>
    </div>
  )
}
