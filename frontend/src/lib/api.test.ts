import { describe, expect, it, vi } from 'vitest'
import { ApiError, MiraApi, type TokenStore } from './api'
import { backoffDelay, wsUrl } from './realtime'

function memStore(initial: string | null = null): TokenStore {
  let v = initial
  return { getRefresh: () => v, setRefresh: (t) => (v = t) }
}

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

const tokens = (n: number) => ({
  access_token: `a${n}`,
  refresh_token: `r${n}`,
  token_type: 'bearer',
  expires_in: 900,
  device_id: null,
})

describe('MiraApi', () => {
  it('stores refresh token on login and sends bearer header', async () => {
    const store = memStore()
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(json(200, tokens(1)))
      .mockResolvedValueOnce(json(200, { id: 'u', username: 'esh' }))
    const api = new MiraApi(store, fetchMock, '/api/v1')
    await api.login('esh', 'pw')
    expect(store.getRefresh()).toBe('r1')
    await api.me()
    expect(fetchMock.mock.calls[1][1].headers.Authorization).toBe('Bearer a1')
  })

  it('refreshes once on 401 and retries, sharing one refresh across concurrent calls', async () => {
    const store = memStore('r0')
    let refreshCalls = 0
    const fetchMock = vi.fn(async (url: string, init: RequestInit) => {
      if (url.endsWith('/auth/refresh')) {
        refreshCalls++
        return json(200, tokens(refreshCalls))
      }
      const auth = (init.headers as Record<string, string>).Authorization
      return auth === 'Bearer a1' ? json(200, []) : json(401, { detail: 'Not authenticated.' })
    })
    const api = new MiraApi(store, fetchMock as unknown as typeof fetch, '')
    await Promise.all([api.devices(), api.audit(), api.me()])
    expect(refreshCalls).toBe(1)
    expect(store.getRefresh()).toBe('r1')
  })

  it('clears the session when refresh is rejected', async () => {
    const store = memStore('stale')
    const onChange = vi.fn()
    const fetchMock = vi.fn().mockResolvedValue(json(401, { detail: 'Invalid refresh token.' }))
    const api = new MiraApi(store, fetchMock, '')
    api.onSessionChange = onChange
    await expect(api.me()).rejects.toBeInstanceOf(ApiError)
    expect(store.getRefresh()).toBeNull()
    expect(onChange).toHaveBeenCalledWith(false)
  })

  it('keeps the session on network failure', async () => {
    const store = memStore('r0')
    const api = new MiraApi(store, vi.fn().mockRejectedValue(new TypeError('offline')), '')
    const err = await api.me().catch((e) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect(err.status).toBe(0)
    expect(store.getRefresh()).toBe('r0')
  })

  it('surfaces field validation errors', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      json(422, {
        detail: 'Validation failed.',
        errors: [{ field: 'password', message: 'too short' }],
      }),
    )
    const api = new MiraApi(memStore(), fetchMock, '')
    const err = await api.register('esh', 'e@x.com', 'x').catch((e) => e)
    expect(err.fieldErrors).toEqual([{ field: 'password', message: 'too short' }])
  })
})

describe('realtime helpers', () => {
  it('builds ws URLs for relative and absolute bases', () => {
    const loc = { protocol: 'https:', host: 'mira.example' } as Location
    expect(wsUrl('/api/v1', loc)).toBe('wss://mira.example/api/v1/ws')
    expect(wsUrl('http://localhost:8000/api/v1', loc)).toBe('ws://localhost:8000/api/v1/ws')
  })

  it('backs off exponentially with a 30s cap', () => {
    expect(backoffDelay(0, () => 0)).toBe(250)
    expect(backoffDelay(3, () => 1)).toBe(4000)
    expect(backoffDelay(20, () => 1)).toBe(30000)
  })
})
