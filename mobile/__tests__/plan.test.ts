import { describe, expect, it } from '@jest/globals'
import { chooseStt, planNotifications, speechRate } from '../src/lib/plan'
import type { Capability, Reminder, Settings } from '../src/lib/types'
import { apiBase, normaliseServer } from '../src/lib/api'
import { wsUrl } from '../src/lib/realtime'

const now = new Date('2026-12-01T10:00:00Z')
const rem = (id: string, due: string, status: Reminder['status'] = 'scheduled'): Reminder => ({
  id,
  text: `r${id}`,
  due_at: due,
  timezone: 'UTC',
  repeat: null,
  status,
  source: 'manual',
  fired_at: null,
  acknowledged_at: null,
  created_at: null,
})

describe('planNotifications', () => {
  it('keeps upcoming scheduled reminders, soonest first, within the limit', () => {
    const plan = planNotifications(
      [
        rem('late', '2026-12-03T10:00:00Z'),
        rem('past', '2026-12-01T09:00:00Z'),
        rem('soon', '2026-12-01T10:05:00Z'),
        rem('done', '2026-12-02T10:00:00Z', 'done'),
        rem('mid', '2026-12-02T10:00:00Z'),
      ],
      now,
      2,
    )
    expect(plan.map((p) => p.id)).toEqual(['soon', 'mid'])
    expect(plan[0].date.toISOString()).toBe('2026-12-01T10:05:00.000Z')
  })
})

describe('chooseStt', () => {
  const caps = (ids: string[]): Capability[] =>
    ids.map((id) => ({ id, label: id, available: true, reason: null }))
  const settings = (stt: Settings['voice']['stt_provider']) =>
    ({ voice: { stt_provider: stt, speed: 1 } }) as unknown as Settings

  it('respects an explicit server engine', () => {
    expect(chooseStt(settings('openai'), [])).toBe('openai')
  })
  it('prefers the free local engine for auto', () => {
    expect(chooseStt(settings('auto'), caps(['local_listening', 'cloud_voice']))).toBe('local')
    expect(chooseStt(settings('browser'), caps(['cloud_voice']))).toBe('gemini')
  })
  it('returns null when nothing can listen', () => {
    expect(chooseStt(settings('auto'), [])).toBeNull()
  })
  it('clamps speech rate', () => {
    expect(speechRate({ voice: { speed: 3 } } as unknown as Settings)).toBe(2)
  })
})

describe('server addresses', () => {
  it('normalises what people type', () => {
    expect(normaliseServer(' mira.example.com/ ')).toBe('https://mira.example.com')
    expect(apiBase('http://192.168.1.5:8000')).toBe('http://192.168.1.5:8000/api/v1')
    expect(wsUrl(apiBase('mira.example.com'))).toBe('wss://mira.example.com/api/v1/ws')
    expect(wsUrl(apiBase('http://10.0.0.2:8000'))).toBe('ws://10.0.0.2:8000/api/v1/ws')
  })
})
