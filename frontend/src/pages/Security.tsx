import { useEffect, useState } from 'react'
import { api, ApiError, type AuditEvent } from '../lib/api'

export function Security() {
  const [events, setEvents] = useState<AuditEvent[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api
      .audit(100)
      .then(setEvents)
      .catch((e) => setError(e instanceof ApiError ? e.message : 'Could not load activity.'))
  }, [])

  return (
    <div className="mx-auto max-w-3xl">
      <h1 className="font-display text-2xl font-light">Privacy & security</h1>
      <p className="mt-1 text-sm text-mist">
        Account activity recorded by MIRA. Memory controls arrive in Phase 3 and task permissions
        in Phase 6.
      </p>
      {error && (
        <p role="alert" className="mt-4 text-sm text-danger">
          {error}
        </p>
      )}
      <div className="glass mt-6 overflow-hidden rounded-xl">
        <table className="w-full text-left text-sm">
          <thead className="text-xs uppercase tracking-wider text-mist">
            <tr className="border-b border-line">
              <th className="px-4 py-2 font-normal">When</th>
              <th className="px-4 py-2 font-normal">Event</th>
              <th className="hidden px-4 py-2 font-normal sm:table-cell">Details</th>
            </tr>
          </thead>
          <tbody>
            {events?.map((e) => (
              <tr key={e.id} className="border-b border-line/50 last:border-0">
                <td className="whitespace-nowrap px-4 py-2 text-mist">
                  {new Date(e.timestamp).toLocaleString()}
                </td>
                <td className="px-4 py-2 font-mono text-xs text-cyan">{e.event_type}</td>
                <td className="hidden px-4 py-2 sm:table-cell">{e.description}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
