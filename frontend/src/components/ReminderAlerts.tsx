/**
 * Shows reminders when they're due, on every signed-in device. Missed ones (device was off or
 * offline) are fetched again whenever the realtime link comes back. Dismissing on one device
 * dismisses everywhere. Also shows a system notification when the browser allows it, and reads
 * the reminder aloud if auto-speak is on and the assistant is idle.
 */
import { useCallback, useEffect, useRef, useState } from 'react'
import { endpoints, type Reminder } from '../lib/endpoints'
import { useSession } from '../lib/session'
import { formatWhen } from '../lib/time'
import { useVoice } from '../lib/voice/VoiceProvider'

interface Alert {
  id: string
  text: string
  when: string
  late: boolean
}

function fromReminder(r: Reminder): Alert {
  return { id: r.id, text: r.text, when: r.fired_at ?? r.due_at, late: r.status === 'missed' }
}

export function ReminderAlerts() {
  const { rt, link, settings } = useSession()
  const voice = useVoice()
  const [alerts, setAlerts] = useState<Alert[]>([])
  const speakRef = useRef({ voice, settings })
  useEffect(() => {
    speakRef.current = { voice, settings }
  })

  const refresh = useCallback(() => {
    endpoints
      .reminderAlerts()
      .then((rows) => setAlerts(rows.map(fromReminder)))
      .catch(() => {})
  }, [])

  useEffect(() => {
    if (link === 'online') refresh()
  }, [link, refresh])

  useEffect(() => {
    return rt.subscribe((ev) => {
      if (ev.type === 'reminder.ack') {
        setAlerts((a) => a.filter((x) => x.id !== ev.id))
        return
      }
      if (ev.type !== 'reminder') return
      const alert: Alert = {
        id: String(ev.id),
        text: String(ev.text),
        when: String(ev.due_at),
        late: Boolean(ev.late),
      }
      setAlerts((a) => [alert, ...a.filter((x) => x.id !== alert.id)])
      try {
        if (typeof Notification !== 'undefined' && Notification.permission === 'granted') {
          new Notification('Reminder', { body: alert.text, tag: alert.id })
        }
      } catch {
        // Some browsers only allow notifications from a service worker; the banner still shows.
      }
      const { voice: v, settings: s } = speakRef.current
      if (s?.voice.auto_speak && v.state === 'idle') void v.speak(`Reminder: ${alert.text}`)
    })
  }, [rt])

  async function dismiss(id: string) {
    setAlerts((a) => a.filter((x) => x.id !== id))
    await endpoints.ackReminder(id).catch(() => {})
  }

  if (alerts.length === 0) return null
  return (
    <div
      role="region"
      aria-label="Reminders"
      className="fixed top-4 right-4 left-4 z-50 ml-auto flex max-w-sm flex-col gap-2"
    >
      {alerts.slice(0, 4).map((a) => (
        <div
          key={a.id}
          role="alert"
          className="flex items-start gap-3 rounded-xl border border-amber-400/40 bg-slate-900/95 p-3 text-sm shadow-lg"
        >
          <span aria-hidden="true" className="mt-1 h-2 w-2 shrink-0 rounded-full bg-amber-300" />
          <div className="min-w-0 flex-1">
            <div className="break-words text-frost">{a.text}</div>
            <div className="text-xs text-mist">
              {a.late ? `Missed while offline · ${formatWhen(a.when)}` : formatWhen(a.when)}
            </div>
          </div>
          <button
            type="button"
            className="shrink-0 text-xs text-mist hover:text-cyan"
            onClick={() => void dismiss(a.id)}
          >
            Dismiss
          </button>
        </div>
      ))}
      {alerts.length > 4 && (
        <div className="text-right text-xs text-mist">and {alerts.length - 4} more</div>
      )}
    </div>
  )
}
