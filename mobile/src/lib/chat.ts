/** (Mobile copy of frontend/src/lib/chat.ts.) Chat controller: sends a turn over the realtime link and folds streamed events into state. */
import type { ChatMsg, RouteInfo } from './types'
import type { Realtime, ServerEvent } from './realtime'
import { localZone } from './time'

export interface LiveTurn {
  requestId: string
  text: string
  route: RouteInfo | null
  status: string | null
  fallback: string | null
}

export interface TurnHandlers {
  onConversation: (id: string, title: string) => void
  onUpdate: (live: LiveTurn) => void
  onDone: (msg: ChatMsg) => void
  onError: (message: string) => void
  onCancelled: () => void
}

let counter = 0

export function startTurn(
  rt: Realtime,
  params: {
    text: string
    conversationId: string | null
    mode?: string
    voice?: boolean
  },
  h: TurnHandlers,
): { requestId: string; cancel: () => void } | null {
  const requestId = `r${Date.now().toString(36)}${(counter++).toString(36)}`
  const live: LiveTurn = { requestId, text: '', route: null, status: null, fallback: null }
  const off = rt.subscribe((ev: ServerEvent) => {
    if (ev.type === 'disconnected') {
      off()
      h.onError('Connection lost while answering. Your message was saved; try again.')
      return
    }
    if (ev.request_id !== requestId) return
    switch (ev.type) {
      case 'conversation':
        h.onConversation(String(ev.conversation_id), String(ev.title))
        break
      case 'route':
        live.route = ev as unknown as RouteInfo
        h.onUpdate({ ...live })
        break
      case 'status':
        live.status = String(ev.text)
        h.onUpdate({ ...live })
        break
      case 'delta':
        live.text += String(ev.text)
        live.status = null
        h.onUpdate({ ...live })
        break
      case 'reset':
        live.text = ''
        h.onUpdate({ ...live })
        break
      case 'fallback':
        live.fallback = `${ev.from} failed (${ev.reason}); switching to ${ev.to}`
        h.onUpdate({ ...live })
        break
      case 'done':
        off()
        h.onDone(ev.message as ChatMsg)
        break
      case 'error':
        off()
        h.onError(String(ev.message))
        break
      case 'cancelled':
        off()
        h.onCancelled()
        break
    }
  })
  const sent = rt.send({
    type: 'chat',
    request_id: requestId,
    text: params.text,
    conversation_id: params.conversationId,
    mode: params.mode,
    voice: params.voice ?? false,
    timezone: localZone(),
  })
  if (!sent) {
    off()
    return null
  }
  return { requestId, cancel: () => rt.send({ type: 'cancel', request_id: requestId }) }
}
