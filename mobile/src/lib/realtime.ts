/**
 * (Mobile copy of frontend/src/lib/realtime.ts.) Authenticated WebSocket to the backend with automatic reconnect (exponential backoff + jitter).
 * Carries streamed chat responses, interruptions and cross-device sync events.
 */
import type { MiraApi } from './api'

export type LinkState = 'connecting' | 'online' | 'offline'
export type ServerEvent = { type: string; request_id?: string; [k: string]: unknown }
type Listener = (ev: ServerEvent) => void

export interface RealtimeOptions {
  onState: (s: LinkState) => void
}

/** http(s)://host/api/v1 -> ws(s)://host/api/v1/ws */
export function wsUrl(apiBaseUrl: string): string {
  return apiBaseUrl.replace(/^http/, 'ws') + '/ws'
}

export function backoffDelay(attempt: number, rand = Math.random): number {
  const capped = Math.min(30_000, 500 * 2 ** attempt)
  return capped / 2 + rand() * (capped / 2)
}

export class Realtime {
  private ws: WebSocket | null = null
  private ready = false
  private attempt = 0
  private timer: ReturnType<typeof setTimeout> | null = null
  private heartbeat: ReturnType<typeof setInterval> | null = null
  private stopped = false
  private listeners = new Set<Listener>()

  private readonly api: MiraApi
  private readonly opts: RealtimeOptions
  private readonly url: string

  constructor(api: MiraApi, apiBaseUrl: string, opts: RealtimeOptions) {
    this.api = api
    this.url = wsUrl(apiBaseUrl)
    this.opts = opts
  }

  get online() {
    return this.ready
  }

  subscribe(fn: Listener): () => void {
    this.listeners.add(fn)
    return () => this.listeners.delete(fn)
  }

  /** Send a message. Returns false when not connected (caller decides how to retry). */
  send(msg: Record<string, unknown>): boolean {
    if (!this.ws || !this.ready) return false
    this.ws.send(JSON.stringify(msg))
    return true
  }

  start() {
    this.stopped = false
    void this.connect()
  }

  stop() {
    this.stopped = true
    if (this.timer) clearTimeout(this.timer)
    if (this.heartbeat) clearInterval(this.heartbeat)
    this.ws?.close(1000)
    this.ws = null
    this.ready = false
  }

  private async connect() {
    if (this.stopped) return
    this.opts.onState('connecting')
    let token = this.api.access
    if (!token) {
      try {
        await this.api.refresh()
        token = this.api.access
      } catch {
        token = null
      }
    }
    if (!token) return this.schedule()
    const ws = new WebSocket(this.url)
    this.ws = ws
    ws.onopen = () => ws.send(JSON.stringify({ type: 'auth', token }))
    ws.onmessage = (ev) => {
      let msg: ServerEvent
      try {
        msg = JSON.parse(ev.data as string)
      } catch {
        return
      }
      if (msg.type === 'ready') {
        this.attempt = 0
        this.ready = true
        this.opts.onState('online')
        this.heartbeat = setInterval(() => ws.send(JSON.stringify({ type: 'ping' })), 25_000)
      }
      for (const fn of this.listeners) fn(msg)
    }
    ws.onclose = (ev) => {
      if (this.heartbeat) clearInterval(this.heartbeat)
      const wasReady = this.ready
      this.ws = null
      this.ready = false
      if (wasReady) for (const fn of this.listeners) fn({ type: 'disconnected' })
      if (this.stopped) return
      if (ev.code === 4401) this.api.refresh().catch(() => {})
      this.schedule()
    }
  }

  private schedule() {
    this.opts.onState('offline')
    if (this.stopped) return
    this.timer = setTimeout(() => void this.connect(), backoffDelay(this.attempt++))
  }
}
