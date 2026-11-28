import { useState, type FormEvent } from 'react'
import { Orb } from '../components/Orb'
import { ApiError } from '../lib/api'
import { useAuth } from '../lib/auth'

type Mode = 'login' | 'register'

export function AuthPage() {
  const { login, register } = useAuth()
  const [mode, setMode] = useState<Mode>('login')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({})

  async function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const f = new FormData(e.currentTarget)
    setBusy(true)
    setError(null)
    setFieldErrors({})
    try {
      if (mode === 'login') {
        await login(String(f.get('identifier')), String(f.get('password')))
      } else {
        await register(String(f.get('username')), String(f.get('email')), String(f.get('password')))
      }
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message)
        setFieldErrors(Object.fromEntries(err.fieldErrors.map((x) => [x.field, x.message])))
      } else {
        setError('Unexpected error.')
      }
    } finally {
      setBusy(false)
    }
  }

  const input =
    'w-full rounded-lg border border-line bg-void/60 px-3 py-2.5 text-frost placeholder:text-mist/60 outline-none focus:border-cyan focus:ring-2 focus:ring-cyan/20'

  return (
    <div className="grid min-h-full place-items-center p-4">
      <div className="flex w-full max-w-sm flex-col items-center">
        <Orb state={busy ? 'processing' : 'idle'} size={180} />
        <h1 className="mt-4 font-display text-3xl font-light tracking-[0.35em]">MIRA</h1>
        <p className="mb-8 mt-1 text-sm text-mist">
          {mode === 'login' ? 'Welcome back.' : 'Let’s get acquainted.'}
        </p>
        <form onSubmit={onSubmit} className="glass w-full space-y-4 rounded-2xl p-6" noValidate>
          {mode === 'register' ? (
            <>
              <Field label="Username" error={fieldErrors.username}>
                <input name="username" autoComplete="username" required className={input} />
              </Field>
              <Field label="Email" error={fieldErrors.email}>
                <input name="email" type="email" autoComplete="email" required className={input} />
              </Field>
            </>
          ) : (
            <Field label="Username or email">
              <input name="identifier" autoComplete="username" required className={input} />
            </Field>
          )}
          <Field
            label="Password"
            error={fieldErrors.password}
            hint={mode === 'register' ? 'At least 10 characters.' : undefined}
          >
            <input
              name="password"
              type="password"
              autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
              required
              className={input}
            />
          </Field>
          {error && (
            <p role="alert" className="text-sm text-danger">
              {error}
            </p>
          )}
          <button
            type="submit"
            disabled={busy}
            className="w-full rounded-lg bg-gradient-to-r from-cyan to-violet py-2.5 font-medium text-void transition-opacity disabled:opacity-60"
          >
            {busy ? 'One moment…' : mode === 'login' ? 'Sign in' : 'Create account'}
          </button>
        </form>
        <button
          type="button"
          className="mt-4 text-sm text-mist hover:text-cyan"
          onClick={() => {
            setMode(mode === 'login' ? 'register' : 'login')
            setError(null)
            setFieldErrors({})
          }}
        >
          {mode === 'login' ? 'New here? Create an account' : 'Already have an account? Sign in'}
        </button>
      </div>
    </div>
  )
}

function Field({
  label,
  error,
  hint,
  children,
}: {
  label: string
  error?: string
  hint?: string
  children: React.ReactNode
}) {
  return (
    <label className="block space-y-1.5">
      <span className="text-xs uppercase tracking-wider text-mist">{label}</span>
      {children}
      {error ? (
        <span className="block text-xs text-danger">{error}</span>
      ) : (
        hint && <span className="block text-xs text-mist/70">{hint}</span>
      )}
    </label>
  )
}
