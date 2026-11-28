/**
 * Connected services: link your own Google or Microsoft account for calendar and email.
 * Each person uses their own free OAuth app (client ID and secret), so nothing is shared
 * between users and nothing is paid. Secrets are stored encrypted on the server.
 */
import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { useSearchParams } from 'react-router-dom'
import { ApiError } from '../lib/api'
import { endpoints, type IntegrationStatus } from '../lib/endpoints'
import { useSession } from '../lib/session'
import { buttonCls, Card, ghostCls, inputCls } from '../components/ui'

const STATUS: Record<IntegrationStatus['status'], { label: string; cls: string }> = {
  connected: { label: 'Connected', cls: 'bg-ok/15 text-ok' },
  disconnected: { label: 'Not connected', cls: 'bg-white/10 text-mist' },
  error: { label: 'Problem', cls: 'bg-danger/15 text-danger' },
  expired: { label: 'Sign in again', cls: 'bg-amber-400/15 text-amber-300' },
}

function Steps({
  provider,
  redirect,
  console,
}: {
  provider: string
  redirect: string
  console: string
}) {
  const link = (
    <a href={console} target="_blank" rel="noreferrer" className="text-cyan underline">
      {provider === 'google' ? 'Google Cloud console' : 'Microsoft Entra admin center'}
    </a>
  )
  const steps: ReactNode[] =
    provider === 'google'
      ? [
          <>Open the {link} and create a project (free).</>,
          <>Under "APIs and services", enable the Gmail API and the Google Calendar API.</>,
          <>
            Set up the OAuth consent screen as "External", leave it in testing, and add your own
            Google address as a test user.
          </>,
          <>Create an OAuth client ID of type "Web application".</>,
          <>
            Add this authorised redirect URI: <Copy text={redirect} />
          </>,
          <>Paste the client ID and client secret below, then press Connect.</>,
        ]
      : [
          <>Open the {link} and register a new app (free).</>,
          <>
            For supported accounts, choose "Accounts in any organizational directory and personal
            Microsoft accounts".
          </>,
          <>
            Add a "Web" platform with this redirect URI: <Copy text={redirect} />
          </>,
          <>Under "Certificates and secrets", create a client secret and copy its value.</>,
          <>
            Under "API permissions", add the delegated Microsoft Graph permissions User.Read,
            Calendars.ReadWrite, Mail.ReadWrite and Mail.Send.
          </>,
          <>Paste the application (client) ID and the secret below, then press Connect.</>,
        ]
  return (
    <ol className="list-decimal space-y-1 pl-5 text-sm text-frost/90">
      {steps.map((s, i) => (
        <li key={i}>{s}</li>
      ))}
    </ol>
  )
}

function Copy({ text }: { text: string }) {
  const [done, setDone] = useState(false)
  return (
    <span className="inline-flex max-w-full items-center gap-2 align-middle">
      <code className="min-w-0 truncate rounded bg-void/60 px-1.5 py-0.5 text-xs">{text}</code>
      <button
        type="button"
        className="shrink-0 text-xs text-cyan"
        onClick={() =>
          void navigator.clipboard?.writeText(text).then(() => {
            setDone(true)
            setTimeout(() => setDone(false), 1500)
          })
        }
      >
        {done ? 'Copied' : 'Copy'}
      </button>
    </span>
  )
}

function ProviderCard({
  info,
  onChange,
  setError,
}: {
  info: IntegrationStatus
  onChange: (rows: IntegrationStatus[]) => void
  setError: (m: string | null) => void
}) {
  const [editing, setEditing] = useState(!info.client_configured)
  const [clientId, setClientId] = useState('')
  const [secret, setSecret] = useState('')
  const [busy, setBusy] = useState(false)
  const status = STATUS[info.status]
  const name = info.provider === 'google' ? 'Google' : 'Microsoft'

  async function run(fn: () => Promise<void>) {
    setBusy(true)
    setError(null)
    try {
      await fn()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'That did not work.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card
      title={info.label}
      description={
        info.account
          ? `Signed in as ${info.account}`
          : 'Calendar events and email, with your approval before anything is sent.'
      }
      aside={
        <span
          className={`whitespace-nowrap rounded px-2 py-0.5 text-[10px] uppercase tracking-wider ${status.cls}`}
        >
          {status.label}
        </span>
      }
    >
      {info.last_error && (
        <p role="alert" className="mb-3 text-sm text-danger">
          {info.last_error}
        </p>
      )}

      {editing ? (
        <div className="space-y-4">
          <Steps provider={info.provider} redirect={info.redirect_uri} console={info.console_url} />
          <form
            className="grid gap-3"
            onSubmit={(e) => {
              e.preventDefault()
              void run(async () => {
                onChange(await endpoints.saveIntegrationClient(info.provider, clientId, secret))
                setClientId('')
                setSecret('')
                setEditing(false)
              })
            }}
          >
            <label className="text-sm">
              Client ID
              <input
                className={`${inputCls} mt-1`}
                value={clientId}
                autoComplete="off"
                onChange={(e) => setClientId(e.target.value)}
              />
            </label>
            <label className="text-sm">
              Client secret
              <input
                className={`${inputCls} mt-1`}
                type="password"
                value={secret}
                autoComplete="off"
                onChange={(e) => setSecret(e.target.value)}
              />
            </label>
            <div className="flex gap-2">
              <button
                type="submit"
                className={buttonCls}
                disabled={busy || clientId.trim().length < 8 || secret.trim().length < 8}
              >
                Save app details
              </button>
              {info.client_configured && (
                <button type="button" className={ghostCls} onClick={() => setEditing(false)}>
                  Cancel
                </button>
              )}
            </div>
            <p className="text-xs text-mist">
              The secret is encrypted on your MIRA server and never shown again.
            </p>
          </form>
        </div>
      ) : (
        <div className="flex flex-wrap items-center gap-2">
          {info.status !== 'connected' ? (
            <button
              type="button"
              className={buttonCls}
              disabled={busy}
              onClick={() =>
                void run(async () => {
                  const { url } = await endpoints.authorizeIntegration(info.provider)
                  window.location.assign(url)
                })
              }
            >
              {info.status === 'expired' ? `Sign in to ${name} again` : `Connect ${name}`}
            </button>
          ) : (
            <button
              type="button"
              className={ghostCls}
              disabled={busy}
              onClick={() =>
                void run(async () => onChange(await endpoints.disconnectIntegration(info.provider)))
              }
            >
              Disconnect
            </button>
          )}
          <button type="button" className={ghostCls} onClick={() => setEditing(true)}>
            Change app details
          </button>
          <button
            type="button"
            className="text-sm text-mist hover:text-danger"
            disabled={busy}
            onClick={() =>
              void run(async () => {
                onChange(await endpoints.disconnectIntegration(info.provider, true))
                setEditing(true)
              })
            }
          >
            Remove everything
          </button>
          {info.client_id_hint && (
            <span className="text-xs text-mist">App {info.client_id_hint}…</span>
          )}
        </div>
      )}
    </Card>
  )
}

export function ServicesPage() {
  const { rt, capabilities, reloadCapabilities } = useSession()
  const [rows, setRows] = useState<IntegrationStatus[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [params, setParams] = useSearchParams()
  const [notice] = useState(() => {
    const p = params.get('provider')
    const name = p === 'microsoft' ? 'Microsoft' : 'Google'
    if (params.get('connected')) return { ok: true, text: `${name} is connected.` }
    if (params.get('error')) return { ok: false, text: `${name}: ${params.get('error')}` }
    return null
  })

  const load = useCallback(async () => setRows(await endpoints.integrations()), [])
  useEffect(() => {
    if (params.toString()) setParams({}, { replace: true })
    void load().catch((e: unknown) =>
      setError(e instanceof ApiError ? e.message : 'Could not load connected services.'),
    )
    void reloadCapabilities().catch(() => {})
    return rt.subscribe((ev) => {
      if (ev.type === 'sync' && ev.entity === 'integrations') {
        void load().catch(() => {})
        void reloadCapabilities().catch(() => {})
      }
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps -- params are read once on arrival
  }, [rt, load, reloadCapabilities])

  const cap = capabilities.find((c) => c.id === 'calendar_mail')
  const claudeMissing = !capabilities.find((c) => c.id === 'tasks')?.available

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <header>
        <h1 className="font-display text-2xl font-light">Connected services</h1>
        <p className="mt-1 text-sm text-mist">
          Let MIRA read your calendar and email, add events and write drafts. Sending an email
          always waits for your approval. You use your own free Google or Microsoft app, so your
          data goes only between your MIRA server and your account.
        </p>
      </header>
      {notice && (
        <p
          role="status"
          className={`rounded-lg px-3 py-2 text-sm ${notice.ok ? 'bg-ok/10 text-ok' : 'bg-danger/10 text-danger'}`}
        >
          {notice.text}
        </p>
      )}
      {error && (
        <p role="alert" className="text-sm text-danger">
          {error}
        </p>
      )}
      {claudeMissing && cap && (
        <p className="rounded-lg border border-line px-3 py-2 text-sm text-mist">{cap.reason}</p>
      )}
      {rows?.map((r) => (
        <ProviderCard key={r.provider} info={r} onChange={setRows} setError={setError} />
      ))}
      <p className="text-xs text-mist">
        Google keeps apps in testing mode limited to the test users you add, which is all you need
        for your own account. Sign-ins for apps in testing expire after 7 days, after which MIRA
        asks you to sign in again.
      </p>
    </div>
  )
}
