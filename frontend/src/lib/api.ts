/**
 * Typed client for the MIRA backend.
 *
 * - Access tokens live in memory only.
 * - The refresh token is persisted through a TokenStore. The browser build uses localStorage;
 *   the Tauri desktop build (Phase 6) and mobile apps (Phase 8) will plug in OS-keychain stores.
 * - A 401 triggers exactly one refresh (concurrent requests share it), then the request retries.
 */

export const API_BASE = (import.meta.env.VITE_API_BASE as string | undefined) ?? '/api/v1'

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

export const localTokenStore: TokenStore = {
  getRefresh: () => {
    try {
      return localStorage.getItem('mira.refresh')
    } catch {
      return null
    }
  },
  setRefresh: (token) => {
    try {
      if (token) localStorage.setItem('mira.refresh', token)
      else localStorage.removeItem('mira.refresh')
    } catch {
      /* storage unavailable (private mode): session lasts until reload */
    }
  },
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

  constructor(
    store: TokenStore = localTokenStore,
    fetchImpl: typeof fetch = (...a) => fetch(...a),
    base: string = API_BASE,
  ) {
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
      throw new ApiError(0, 'Cannot reach the MIRA server. Check that the backend is running.')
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

export const api = new MiraApi()

export function detectDevice(): DeviceInfo {
  const ua = typeof navigator === 'undefined' ? '' : navigator.userAgent
  const platform: Platform = /Android/i.test(ua)
    ? 'android'
    : /iPhone|iPad|iPod/i.test(ua)
      ? 'ios'
      : 'web'
  const browser = /Edg\//.test(ua)
    ? 'Edge'
    : /Chrome\//.test(ua)
      ? 'Chrome'
      : /Firefox\//.test(ua)
        ? 'Firefox'
        : /Safari\//.test(ua)
          ? 'Safari'
          : 'Browser'
  const os = /Windows/.test(ua)
    ? 'Windows'
    : /Mac OS/.test(ua)
      ? 'macOS'
      : /Android/.test(ua)
        ? 'Android'
        : /iPhone|iPad/.test(ua)
          ? 'iOS'
          : /Linux/.test(ua)
            ? 'Linux'
            : ''
  return { device_name: `${browser}${os ? ` on ${os}` : ''}`, platform }
}
