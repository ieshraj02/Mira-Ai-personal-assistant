/**
 * Typed client for the MIRA backend (mobile). Same behaviour as frontend/src/lib/api.ts:
 * access token in memory only, one shared refresh on 401. The refresh token lives in the
 * phone's secure storage (iOS Keychain / Android Keystore) via secureTokenStore below.
 */
import * as SecureStore from 'expo-secure-store'

export type Platform = 'windows' | 'android' | 'ios' | 'web' | 'macos' | 'linux'

export interface TokenPair {
  access_token: string
  refresh_token: string
  token_type: 'bearer'
  expires_in: number
  device_id: string | null
}

export interface User {
  id: string
  username: string
  email: string
  created_at: string
}

export interface Device {
  id: string
  device_name: string
  platform: Platform
  last_active: string
  revoked_at: string | null
  current: boolean
}

export interface AuditEvent {
  id: string
  device_id: string | null
  event_type: string
  description: string
  timestamp: string
}

export interface FieldError {
  field: string
  message: string
}

export class ApiError extends Error {
  readonly status: number
  readonly fieldErrors: FieldError[]
  constructor(status: number, message: string, fieldErrors: FieldError[] = []) {
    super(message)
    this.status = status
    this.fieldErrors = fieldErrors
  }
}

export interface TokenStore {
  getRefresh(): string | null
  setRefresh(token: string | null): void
}

export interface DeviceInfo {
  device_name: string
  platform: Platform
}

export class MiraApi {
  private accessToken: string | null = null
  private refreshing: Promise<boolean> | null = null
  onSessionChange: (signedIn: boolean) => void = () => {}

  private readonly store: TokenStore
  private readonly fetchImpl: typeof fetch
  private readonly base: string

  constructor(store: TokenStore, base: string, fetchImpl: typeof fetch = (...a) => fetch(...a)) {
    this.store = store
    this.fetchImpl = fetchImpl
    this.base = base
  }

  get access(): string | null {
    return this.accessToken
  }

  hasStoredSession(): boolean {
    return this.store.getRefresh() !== null
  }

  async register(username: string, email: string, password: string, device?: DeviceInfo) {
    const tokens = await this.raw<TokenPair>('POST', '/auth/register', {
      username,
      email,
      password,
      device,
    })
    this.setTokens(tokens)
  }

  async login(identifier: string, password: string, device?: DeviceInfo) {
    const tokens = await this.raw<TokenPair>('POST', '/auth/login', {
      identifier,
      password,
      device,
    })
    this.setTokens(tokens)
  }

  async logout() {
    const rt = this.store.getRefresh()
    this.clear()
    if (rt) {
      try {
        await this.raw('POST', '/auth/logout', { refresh_token: rt })
      } catch {
        /* already signed out locally; server-side token will expire */
      }
    }
  }

  /** Get a fresh access token using the stored refresh token. Single-flight. */
  refresh(): Promise<boolean> {
    if (!this.refreshing) {
      this.refreshing = (async () => {
        const rt = this.store.getRefresh()
        if (!rt) return false
        try {
          this.setTokens(await this.raw<TokenPair>('POST', '/auth/refresh', { refresh_token: rt }))
          return true
        } catch (e) {
          // Only a definitive rejection ends the session; network errors keep the token.
          if (e instanceof ApiError && e.status === 401) this.clear()
          throw e
        } finally {
          this.refreshing = null
        }
      })()
    }
    return this.refreshing
  }

  /** Authenticated request to any endpoint (see endpoints.ts for typed wrappers). */
  call = <T>(method: string, path: string, body?: unknown) => this.authed<T>(method, path, body)

  /** Authenticated multipart upload. */
  async upload<T>(path: string, form: FormData): Promise<T> {
    if (!this.accessToken) await this.refresh()
    const send = () =>
      this.fetchImpl(`${this.base}${path}`, {
        method: 'POST',
        headers: this.accessToken ? { Authorization: `Bearer ${this.accessToken}` } : {},
        body: form,
      })
    let res = await send()
    if (res.status === 401 && (await this.refresh())) res = await send()
    const data = await res.json().catch(() => null)
    if (!res.ok) throw new ApiError(res.status, data?.detail ?? `Upload failed (${res.status})`, data?.errors ?? [])
    return data as T
  }

  /** Authenticated binary fetch (audio). */
  async blob(method: string, path: string, body?: unknown): Promise<Blob> {
    if (!this.accessToken) await this.refresh()
    const send = () =>
      this.fetchImpl(`${this.base}${path}`, {
        method,
        headers: {
          ...(this.accessToken ? { Authorization: `Bearer ${this.accessToken}` } : {}),
          ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}),
        },
        body: body === undefined ? undefined : JSON.stringify(body),
      })
    let res = await send()
    if (res.status === 401 && (await this.refresh())) res = await send()
    if (!res.ok) {
      const data = await res.json().catch(() => null)
      throw new ApiError(res.status, data?.detail ?? `Request failed (${res.status})`)
    }
    return res.blob()
  }

  me = () => this.authed<User>('GET', '/me')
  devices = () => this.authed<Device[]>('GET', '/me/devices')
  revokeDevice = (id: string) => this.authed<void>('DELETE', `/me/devices/${id}`)
  audit = (limit = 50) => this.authed<AuditEvent[]>('GET', `/me/audit?limit=${limit}`)
  health = () =>
    this.raw<{ status: string; checks: Record<string, { status: string }> }>(
      'GET',
      '/health/ready',
      undefined,
      undefined,
      true,
    )

  private async authed<T>(method: string, path: string, body?: unknown): Promise<T> {
    if (!this.accessToken) await this.refresh()
    try {
      return await this.raw<T>(method, path, body, this.accessToken ?? undefined)
    } catch (e) {
      if (!(e instanceof ApiError) || e.status !== 401) throw e
      if (!(await this.refresh())) throw e
      return this.raw<T>(method, path, body, this.accessToken ?? undefined)
    }
  }

  private async raw<T>(
    method: string,
    path: string,
    body?: unknown,
    token?: string,
    allowErrorBody = false,
  ): Promise<T> {
    const headers: Record<string, string> = {}
    if (body !== undefined) headers['Content-Type'] = 'application/json'
    if (token) headers.Authorization = `Bearer ${token}`
    let res: Response
    try {
      res = await this.fetchImpl(`${this.base}${path}`, {
        method,
        headers,
        body: body === undefined ? undefined : JSON.stringify(body),
      })
    } catch {
      throw new ApiError(0, 'Cannot reach your MIRA server. Check the address and your connection.')
    }
    if (res.status === 204) return undefined as T
    const data = await res.json().catch(() => null)
    if (!res.ok && !allowErrorBody) {
      throw new ApiError(
        res.status,
        (data && typeof data.detail === 'string' && data.detail) || `Request failed (${res.status})`,
        data?.errors ?? [],
      )
    }
    return data as T
  }

  private setTokens(t: TokenPair) {
    this.accessToken = t.access_token
    this.store.setRefresh(t.refresh_token)
    this.onSessionChange(true)
  }

  private clear() {
    const had = this.accessToken !== null || this.store.getRefresh() !== null
    this.accessToken = null
    this.store.setRefresh(null)
    if (had) this.onSessionChange(false)
  }
}

/** Refresh token in the OS keychain, one entry per server, readable after first unlock. */
export function secureTokenStore(server: string): TokenStore {
  const key = 'mira.refresh.' + server.replace(/[^A-Za-z0-9._-]/g, '_')
  const opts = { keychainAccessible: SecureStore.AFTER_FIRST_UNLOCK }
  return {
    getRefresh: () => {
      try {
        return SecureStore.getItem(key, opts)
      } catch {
        return null
      }
    },
    setRefresh: (token) => {
      try {
        if (token) SecureStore.setItem(key, token, opts)
        else void SecureStore.deleteItemAsync(key, opts)
      } catch {
        /* keychain unavailable: the session lasts until the app closes */
      }
    },
  }
}

/** "mira.example.com" or "http://192.168.1.5:8000" -> base URL of the API. */
export function apiBase(server: string): string {
  return `${normaliseServer(server)}/api/v1`
}

export function normaliseServer(raw: string): string {
  let s = raw.trim().replace(/\/+$/, '')
  if (!/^https?:\/\//i.test(s)) s = `https://${s}`
  return s
}
