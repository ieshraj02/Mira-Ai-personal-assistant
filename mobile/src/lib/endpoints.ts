/** Typed calls the phone app uses (a subset of frontend/src/lib/endpoints.ts). */
import type { MiraApi } from './api'
import { localZone } from './time'
import type {
  ApprovalInfo,
  Capability,
  ChatMsg,
  Conversation,
  Reminder,
  Repeat,
  Settings,
  TaskInfo,
  AgentInfo,
} from './types'

export function endpointsFor(api: MiraApi) {
  return {
    settings: () => api.call<Settings>('GET', '/settings'),
    patchSettings: (patch: Partial<Settings>) => api.call<Settings>('PATCH', '/settings', patch),
    capabilities: () => api.call<Capability[]>('GET', '/capabilities'),
    conversations: () => api.call<Conversation[]>('GET', '/conversations'),
    messages: (id: string) => api.call<ChatMsg[]>('GET', `/conversations/${id}/messages`),

    tasks: () => api.call<TaskInfo[]>('GET', '/tasks?limit=30'),
    task: (id: string) => api.call<TaskInfo>('GET', `/tasks/${id}`),
    createTask: (request: string, idempotency_key: string) =>
      api.call<TaskInfo>('POST', '/tasks', { request, idempotency_key, timezone: localZone() }),
    cancelTask: (id: string) => api.call<TaskInfo>('POST', `/tasks/${id}/cancel`),
    approvals: () => api.call<ApprovalInfo[]>('GET', '/approvals'),
    decide: (id: string, approve: boolean) =>
      api.call<TaskInfo>('POST', `/approvals/${id}`, { approve }),
    agents: () => api.call<AgentInfo[]>('GET', '/agents'),

    reminders: () => api.call<Reminder[]>('GET', '/reminders'),
    reminderAlerts: () => api.call<Reminder[]>('GET', '/reminders/alerts'),
    addReminder: (r: { text: string; due_at: string; timezone: string; repeat: Repeat | null }) =>
      api.call<Reminder>('POST', '/reminders', r),
    cancelReminder: (id: string) => api.call<Reminder>('DELETE', `/reminders/${id}`),
    ackReminder: (id: string) => api.call<Reminder>('POST', `/reminders/${id}/ack`),

    /** Speech to text on the server. `uri` is a local recording (m4a). */
    transcribe: (uri: string, provider: 'local' | 'openai' | 'gemini') => {
      const form = new FormData()
      // React Native's FormData takes a file descriptor object for local files.
      form.append('audio', { uri, name: 'speech.m4a', type: 'audio/mp4' } as unknown as Blob)
      form.append('provider', provider)
      return api.upload<{ text: string }>('/voice/stt', form)
    },
  }
}

export type Endpoints = ReturnType<typeof endpointsFor>
