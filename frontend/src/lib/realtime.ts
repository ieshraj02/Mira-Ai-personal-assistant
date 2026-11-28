/**
 * Authenticated WebSocket to the backend with automatic reconnect (exponential backoff + jitter).
 * Later phases stream assistant state, responses and task updates over this channel.
 */
import { API_BASE, type MiraApi } from './api'

export type LinkState = 'connecting' | 'online' | 'offline'

export interface RealtimeOptions {
  onState: (s: LinkState) => void
  onMessage?: (msg: Record<string, unknown>) => void
}

export function wsUrl(base = API_BASE, loc: Location = window.location): string {
  if (/^https?:\/\//.test(base)) return base.replace(/^http/, 'ws') + '/ws'
  return `${loc.protocol === 'https:' ? 'wss' : 'ws'}://${loc.host}${base}/ws`
}

export function backoffDelay(attempt: number, rand = Math.random): number {
  const capped = Math.min(30_000, 500 * 2 ** attempt)
  return capped / 2 + rand() * (capped / 2)
}

export class Realtime {
  private ws: WebSocket | null = null
  private attempt = 0
  private timer: ReturnType<typeof setTimeout> | null = null
  private heartbeat: ReturnType<typeof setInterval> | null = null
  private stopped = false

  private readonly api: MiraApi
  private readonly opts: RealtimeOptions

  constructor(api: MiraApi, opts: RealtimeOptions) {
    this.api = api
    this.opts = opts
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
    const ws = new WebSocket(wsUrl())
    this.ws = ws
    ws.onopen = () => ws.send(JSON.stringify({ type: 'auth', token }))
    ws.onmessage = (ev) => {
      let msg: Record<string, unknown>
      try {
        msg = JSON.parse(ev.data as string)
      } catch {
        return
      }
      if (msg.type === 'ready') {
        this.attempt = 0
        this.opts.onState('online')
        this.heartbeat = setInterval(() => ws.send(JSON.stringify({ type: 'ping' })), 25_000)
      }
      this.opts.onMessage?.(msg)
    }
    ws.onclose = (ev) => {
      if (this.heartbeat) clearInterval(this.heartbeat)
      this.ws = null
      if (this.stopped) return
      // 4401: token rejected (likely expired) -> refresh before the next attempt.
      if (ev.code === 4401) {
        this.api.refresh().catch(() => {})
      }
      this.schedule()
    }
  }

  private schedule() {
    this.opts.onState('offline')
    if (this.stopped) return
    this.timer = setTimeout(() => void this.connect(), backoffDelay(this.attempt++))
  }
}
