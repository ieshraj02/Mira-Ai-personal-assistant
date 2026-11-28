/**
 * Reminders: add one, see what's coming, cancel. MIRA delivers them to every signed-in device
 * (and shows any you missed when a device comes back online). Tasks can set them too.
 */
import { useCallback, useEffect, useState } from 'react'
import { ApiError } from '../lib/api'
import { endpoints, localZone, type Reminder, type Repeat } from '../lib/endpoints'
import { formatWhen } from '../lib/time'
import { useSession } from '../lib/session'
import { buttonCls, Card, ghostCls, inputCls } from '../components/ui'

const REPEAT_LABEL: Record<Repeat, string> = {
  daily: 'Every day',
  weekdays: 'Every weekday',
  weekly: 'Every week',
}

/** Value for <input type="datetime-local"> one hour from now, in local time. */
function inAnHour(): string {
  const d = new Date(Date.now() + 60 * 60 * 1000)
  d.setSeconds(0, 0)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`
}

export function RemindersPage() {
  const { rt } = useSession()
  const [items, setItems] = useState<Reminder[]>([])
  const [past, setPast] = useState(false)
  const [text, setText] = useState('')
  const [when, setWhen] = useState(inAnHour)
  const [repeat, setRepeat] = useState<Repeat | ''>('')
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [notify, setNotify] = useState<NotificationPermission | 'unsupported'>(() =>
    typeof Notification === 'undefined' ? 'unsupported' : Notification.permission,
  )

  const load = useCallback(async () => setItems(await endpoints.reminders(past)), [past])
  useEffect(() => {
    void load().catch((e: unknown) =>
      setErr(e instanceof ApiError ? e.message : 'Could not load reminders.'),
    )
    return rt.subscribe((ev) => {
      if (ev.type === 'sync' && ev.entity === 'reminders') void load().catch(() => {})
    })
  }, [rt, load])

  async function add() {
    if (!text.trim() || !when) return
    setBusy(true)
    setErr(null)
    try {
      // datetime-local is wall-clock time; Date() reads it in the browser's zone.
      await endpoints.addReminder({
        text: text.trim(),
        due_at: new Date(when).toISOString(),
        timezone: localZone(),
        repeat: repeat || null,
      })
      setText('')
      setWhen(inAnHour())
      setRepeat('')
      await load()
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : 'Could not save the reminder.')
    } finally {
      setBusy(false)
    }
  }

  async function cancel(id: string) {
    setErr(null)
    try {
      await endpoints.cancelReminder(id)
      await load()
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : 'Could not cancel the reminder.')
    }
  }

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <header>
        <h1 className="font-display text-2xl font-light">Reminders</h1>
        <p className="mt-1 text-sm text-mist">
          MIRA reminds you on every device you're signed in on. If a device was off, it shows what
          you missed when it's back. You can also ask in Tasks, like "remind me at 6 to call Mum".
        </p>
      </header>

      {err && (
        <p role="alert" className="text-sm text-danger">
          {err}
        </p>
      )}

      <Card
        title="New reminder"
        aside={
          notify === 'default' ? (
            <button
              type="button"
              className={ghostCls}
              onClick={() => void Notification.requestPermission().then(setNotify)}
            >
              Allow notifications
            </button>
          ) : notify === 'denied' ? (
            <span className="text-xs text-mist">Notifications are blocked in this browser</span>
          ) : null
        }
      >
        <form
          className="grid gap-3 sm:grid-cols-[1fr_auto]"
          onSubmit={(e) => {
            e.preventDefault()
            void add()
          }}
        >
          <label className="sm:col-span-2">
            <span className="sr-only">Remind me to</span>
            <input
              className={inputCls}
              placeholder="Remind me to…"
              value={text}
              maxLength={500}
              onChange={(e) => setText(e.target.value)}
            />
          </label>
          <div className="flex flex-wrap gap-3">
            <label className="flex-1">
              <span className="sr-only">When</span>
              <input
                type="datetime-local"
                className={inputCls}
                value={when}
                onChange={(e) => setWhen(e.target.value)}
              />
            </label>
            <label>
              <span className="sr-only">Repeat</span>
              <select
                className={inputCls}
                value={repeat}
                onChange={(e) => setRepeat(e.target.value as Repeat | '')}
              >
                <option value="">Once</option>
                {(Object.keys(REPEAT_LABEL) as Repeat[]).map((r) => (
                  <option key={r} value={r}>
                    {REPEAT_LABEL[r]}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <button
            type="submit"
            className={`${buttonCls} self-start`}
            disabled={busy || !text.trim()}
          >
            Add
          </button>
        </form>
        <p className="mt-2 text-xs text-mist">Times are in your time zone ({localZone()}).</p>
      </Card>

      <section aria-label="Reminders list">
        <div className="mb-2 flex items-center justify-between">
          <h2 className="font-display text-lg font-light">{past ? 'All reminders' : 'Upcoming'}</h2>
          <label className="flex items-center gap-2 text-sm text-mist">
            <input type="checkbox" checked={past} onChange={(e) => setPast(e.target.checked)} />
            Show past ones
          </label>
        </div>
        <ul className="space-y-2">
          {items.length === 0 && <li className="text-sm text-mist">Nothing scheduled.</li>}
          {items.map((r) => (
            <li
              key={r.id}
              className="glass flex items-center justify-between gap-3 rounded-xl px-4 py-3"
            >
              <div className="min-w-0">
                <div className="break-words text-frost">{r.text}</div>
                <div className="text-xs text-mist">
                  {formatWhen(r.due_at)}
                  {r.repeat && ` · ${REPEAT_LABEL[r.repeat]}`}
                  {r.source === 'task' && ' · set by a task'}
                  {r.status === 'missed' && ' · missed while MIRA was offline'}
                  {r.status === 'done' && ' · done'}
                </div>
              </div>
              {r.status === 'scheduled' && (
                <button
                  type="button"
                  className="shrink-0 text-sm text-mist hover:text-danger"
                  onClick={() => void cancel(r.id)}
                >
                  Cancel
                </button>
              )}
            </li>
          ))}
        </ul>
      </section>
    </div>
  )
}
