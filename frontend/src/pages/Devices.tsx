import { useCallback, useEffect, useState } from 'react'
import { api, ApiError, type Device } from '../lib/api'

export function Devices() {
  const [devices, setDevices] = useState<Device[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [confirming, setConfirming] = useState<string | null>(null)

  const load = useCallback(() => {
    api
      .devices()
      .then(setDevices)
      .catch((e) => setError(e instanceof ApiError ? e.message : 'Could not load devices.'))
  }, [])
  useEffect(load, [load])

  async function revoke(id: string) {
    try {
      await api.revokeDevice(id)
      setConfirming(null)
      load()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Could not revoke device.')
    }
  }

  return (
    <div className="mx-auto max-w-3xl">
      <h1 className="font-display text-2xl font-light">Devices</h1>
      <p className="mt-1 text-sm text-mist">
        Every device signed in to your MIRA account. Revoking a device signs it out immediately.
      </p>
      {error && (
        <p role="alert" className="mt-4 text-sm text-danger">
          {error}
        </p>
      )}
      <ul className="mt-6 space-y-2">
        {devices?.map((d) => (
          <li key={d.id} className="glass flex items-center justify-between rounded-xl px-4 py-3">
            <div>
              <div className="flex items-center gap-2">
                <span>{d.device_name}</span>
                {d.current && (
                  <span className="rounded bg-cyan/15 px-1.5 text-[10px] uppercase text-cyan">
                    This device
                  </span>
                )}
                {d.revoked_at && (
                  <span className="rounded bg-danger/15 px-1.5 text-[10px] uppercase text-danger">
                    Revoked
                  </span>
                )}
              </div>
              <div className="text-xs text-mist">
                {d.platform} · last active {new Date(d.last_active).toLocaleString()}
              </div>
            </div>
            {!d.revoked_at && !d.current && (
              <div className="flex gap-2 text-sm">
                {confirming === d.id ? (
                  <>
                    <button
                      type="button"
                      className="text-mist hover:text-frost"
                      onClick={() => setConfirming(null)}
                    >
                      Cancel
                    </button>
                    <button
                      type="button"
                      className="rounded-md bg-danger/20 px-3 py-1 text-danger hover:bg-danger/30"
                      onClick={() => void revoke(d.id)}
                    >
                      Confirm revoke
                    </button>
                  </>
                ) : (
                  <button
                    type="button"
                    className="text-mist hover:text-danger"
                    onClick={() => setConfirming(d.id)}
                  >
                    Revoke
                  </button>
                )}
              </div>
            )}
          </li>
        ))}
        {devices?.length === 0 && <li className="text-sm text-mist">No devices registered.</li>}
      </ul>
    </div>
  )
}
