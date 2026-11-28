/** Which AI answers, which models are used, how they're doing and what they cost. */
import { useEffect, useState } from 'react'
import { Card, inputCls, Pill } from '../components/ui'
import {
  endpoints,
  type HistoryRow,
  type ProviderStatus,
  type RoutingMode,
  type UsageRow,
} from '../lib/endpoints'
import { useSession } from '../lib/session'

const MODES: { id: RoutingMode; label: string; help: string }[] = [
  { id: 'auto', label: 'Automatic', help: 'Picks Claude or Gemini per request, with fallback.' },
  { id: 'claude', label: 'Claude only', help: 'Every request goes to Claude.' },
  { id: 'gemini', label: 'Gemini only', help: 'Every request goes to Gemini.' },
]

const money = (n: number | null) => (n === null ? 'unknown' : `$${n.toFixed(n < 1 ? 4 : 2)}`)

export function ModelManager() {
  const { settings, saveSettings } = useSession()
  const [status, setStatus] = useState<ProviderStatus[]>([])
  const [usage, setUsage] = useState<{ models: UsageRow[]; estimated_cost_total: number } | null>(null)
  const [history, setHistory] = useState<HistoryRow[]>([])
  const [days, setDays] = useState(7)

  useEffect(() => {
    endpoints.modelStatus().then((s) => setStatus(s.providers)).catch(() => {})
    endpoints.modelHistory(50).then(setHistory).catch(() => {})
  }, [])
  useEffect(() => {
    endpoints.modelUsage(days).then(setUsage).catch(() => {})
  }, [days])

  if (!settings) return <p className="text-mist">Loading…</p>
  const models = settings.models

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <h1 className="font-display text-2xl font-light">Model manager</h1>
      <Card title="Who answers">
        <div className="grid gap-2 sm:grid-cols-3">
          {MODES.map((m) => (
            <label
              key={m.id}
              className={`cursor-pointer rounded-xl border p-3 text-sm ${
                settings.routing_mode === m.id ? 'border-cyan bg-cyan/5' : 'border-line'
              }`}
            >
              <input
                type="radio"
                name="mode"
                className="sr-only"
                checked={settings.routing_mode === m.id}
                onChange={() => void saveSettings({ routing_mode: m.id })}
              />
              <div className="font-medium">{m.label}</div>
              <div className="text-xs text-mist">{m.help}</div>
            </label>
          ))}
        </div>
      </Card>

      <div className="grid gap-4 md:grid-cols-2">
        {status.map((p) => (
          <Card
            key={p.provider}
            title={p.label}
            aside={
              <Pill ok={p.status === 'ok' ? true : p.status === 'not_configured' ? null : false}>
                {p.status.replace('_', ' ')}
              </Pill>
            }
          >
            {!p.configured ? (
              <p className="text-sm text-mist">No key yet. Add one in Settings.</p>
            ) : (
              <div className="space-y-2 text-sm">
                <label className="block">
                  <span className="text-xs text-mist">Model</span>
                  <select
                    className={`${inputCls} mt-1`}
                    value={p.model}
                    onChange={(e) =>
                      void saveSettings({
                        models: {
                          ...models,
                          [p.provider === 'anthropic' ? 'claude_model' : 'gemini_model']: e.target.value,
                        },
                      })
                    }
                  >
                    {!p.available_models.includes(p.model) && <option value={p.model}>{p.model}</option>}
                    {p.available_models.map((m) => (
                      <option key={m} value={m}>
                        {m}
                      </option>
                    ))}
                  </select>
                </label>
                {p.model_listed === false && (
                  <p className="text-xs text-amber-300">This model isn't in the list your key can access.</p>
                )}
                <p className="text-xs text-mist">
                  Last hour: {p.recent_calls} calls, {Math.round(p.recent_error_rate * 100)}% errors
                </p>
                {p.last_error && <p className="text-xs text-danger">{p.last_error}</p>}
              </div>
            )}
          </Card>
        ))}
      </div>

      <Card
        title="Usage"
        description="Costs are estimates from public prices; models without a known price show as unknown."
        aside={
          <select className={`${inputCls} w-auto`} value={days} onChange={(e) => setDays(Number(e.target.value))} aria-label="Period">
            <option value={1}>Today</option>
            <option value={7}>7 days</option>
            <option value={30}>30 days</option>
          </select>
        }
      >
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-xs text-mist">
              <tr>
                <th className="py-1">Model</th>
                <th>Requests</th>
                <th>Errors</th>
                <th>Tokens in / out</th>
                <th>Avg latency</th>
                <th>Est. cost</th>
              </tr>
            </thead>
            <tbody>
              {usage?.models.map((u) => (
                <tr key={`${u.provider}/${u.model}`} className="border-t border-line">
                  <td className="py-1.5 font-mono text-xs">{u.model}</td>
                  <td>{u.requests}</td>
                  <td>{u.errors}</td>
                  <td>
                    {u.input_tokens.toLocaleString()} / {u.output_tokens.toLocaleString()}
                  </td>
                  <td>{u.avg_latency_ms === null ? '–' : `${Math.round(u.avg_latency_ms)} ms`}</td>
                  <td>{money(u.estimated_cost)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {usage && <p className="mt-2 text-xs text-mist">Estimated total: {money(usage.estimated_cost_total)}</p>}
        </div>
      </Card>

      <Card title="Recent requests">
        <ul className="space-y-1 text-xs">
          {history.map((h) => (
            <li key={h.id} className="flex flex-wrap gap-x-3 border-t border-line py-1">
              <span className="text-mist">{new Date(h.timestamp).toLocaleString()}</span>
              <span className="font-mono">{h.model}</span>
              <span>{h.category ?? ''}</span>
              <span className={h.success ? 'text-ok' : 'text-danger'}>{h.success ? 'ok' : h.error_kind}</span>
              <span>{h.latency_ms} ms</span>
            </li>
          ))}
          {!history.length && <li className="text-mist">No requests yet.</li>}
        </ul>
      </Card>
    </div>
  )
}
