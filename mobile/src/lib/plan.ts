/**
 * Pure decisions, kept free of native modules so they're easy to test.
 */
import type { Capability, Reminder, Settings } from './types'

/** iOS keeps at most 64 pending local notifications per app; leave room for others. */
export const MAX_LOCAL_NOTIFICATIONS = 60

export interface PlannedNotification {
  id: string
  text: string
  date: Date
}

/**
 * Which reminders to schedule as on-device notifications: upcoming, scheduled ones, soonest
 * first. A repeating reminder is scheduled for its next time only; the app reschedules it the
 * next time it syncs (the server moves `due_at` forward after each delivery).
 */
export function planNotifications(
  reminders: Reminder[],
  now: Date = new Date(),
  limit = MAX_LOCAL_NOTIFICATIONS,
): PlannedNotification[] {
  return reminders
    .filter((r) => r.status === 'scheduled' && new Date(r.due_at).getTime() > now.getTime())
    .sort((a, b) => new Date(a.due_at).getTime() - new Date(b.due_at).getTime())
    .slice(0, limit)
    .map((r) => ({ id: r.id, text: r.text, date: new Date(r.due_at) }))
}

export type SttChoice = 'local' | 'openai' | 'gemini'

/**
 * Speech recognition on the phone always goes through the server (there's no free on-device
 * recogniser in Expo). Use the user's chosen server engine; for "auto" or "browser", prefer the
 * free local one, then a cloud one the user has a key for.
 */
export function chooseStt(settings: Settings | null, caps: Capability[]): SttChoice | null {
  const can = (id: string) => caps.find((c) => c.id === id)?.available ?? false
  const pick = settings?.voice.stt_provider
  if (pick === 'local' || pick === 'openai' || pick === 'gemini') return pick
  if (can('local_listening')) return 'local'
  if (can('cloud_voice')) return 'gemini'
  return null
}

/** Replies are spoken with the phone's own voice (free, offline), at the user's chosen speed. */
export function speechRate(settings: Settings | null): number {
  const speed = settings?.voice.speed ?? 1
  return Math.min(2, Math.max(0.5, speed))
}
