/** Typed wrappers for the MIRA REST API. */
import { api } from './api'

export type Gender = 'feminine' | 'masculine' | 'neutral'
export type RoutingMode = 'auto' | 'claude' | 'gemini'
export type KeyProvider = 'anthropic' | 'gemini' | 'openai' | 'picovoice' | 'elevenlabs'

export interface Persona {
  humour: number
  formality: number
  friendliness: number
  assertiveness: number
  sarcasm: number
  response_length: 'brief' | 'balanced' | 'detailed'
  style_notes: string
  gender: Gender
}

export interface VoicePrefs {
  provider: 'browser' | 'openai' | 'gemini' | 'elevenlabs' | 'pack'
  voice_id: string | null
  stt_provider: 'auto' | 'browser' | 'openai' | 'gemini'
  speed: number
  style: string | null
  gender: Gender
  input_device: string | null
  output_device: string | null
  auto_speak: boolean
}

export interface WakePrefs {
  enabled: boolean
  sensitivity: number
  listen_timeout_s: number
  keyword: string
}

export interface Settings {
  assistant_name: string
  routing_mode: RoutingMode
  persona: Persona
  voice: VoicePrefs
  wake: WakePrefs
  models: { claude_model: string | null; gemini_model: string | null }
  privacy: { memory_enabled: boolean; confirm_memories: boolean }
}

export interface KeyInfo {
  provider: KeyProvider
  configured: boolean
  key_hint: string | null
  verified_at: string | null
  last_error: string | null
  available_models: string[]
  verification: 'verified' | 'unverified' | 'failed' | 'not_applicable' | 'none'
}

export interface Capability {
  id: string
  label: string
  available: boolean
  reason: string | null
}

export interface Conversation {
  id: string
  title: string
  updated_at: string
}

export interface Citation {
  url: string
  title: string | null
}

export interface RouteInfo {
  mode: string
  category: string
  complexity: number
  providers: string[]
  web_search: boolean
  collaborate: boolean
  reasons: string[]
  limited: string | null
}

export interface ChatMsg {
  id: string
  role: 'user' | 'assistant' | 'system' | 'tool'
  content: string
  provider: string | null
  model: string | null
  meta: {
    route?: RouteInfo
    citations?: Citation[]
    fallback_from?: string
    interrupted?: boolean
    usage?: { input_tokens: number; output_tokens: number; latency_ms: number }
    memories_used?: number
    conversation_id?: string
    [k: string]: unknown
  }
  feedback: number | null
  created_at: string
}

export interface ProviderStatus {
  provider: 'anthropic' | 'gemini'
  label: string
  configured: boolean
  verification: KeyInfo['verification']
  last_error: string | null
  model: string
  model_listed: boolean | null
  available_models: string[]
  recent_calls: number
  recent_error_rate: number
  status: 'ok' | 'degraded' | 'error' | 'not_configured'
}

export interface UsageRow {
  provider: string
  model: string
  requests: number
  errors: number
  input_tokens: number
  output_tokens: number
  avg_latency_ms: number | null
  estimated_cost: number | null
  unpriced_requests: number
}

export interface HistoryRow {
  id: string
  timestamp: string
  provider: string
  model: string
  category: string | null
  success: boolean
  error_kind: string | null
  latency_ms: number
  input_tokens: number
  output_tokens: number
  estimated_cost: number | null
}

export const endpoints = {
  settings: () => api.call<Settings>('GET', '/settings'),
  patchSettings: (patch: Partial<Settings>) => api.call<Settings>('PATCH', '/settings', patch),
  keys: () => api.call<KeyInfo[]>('GET', '/keys'),
  saveKey: (p: KeyProvider, api_key: string) => api.call<KeyInfo>('PUT', `/keys/${p}`, { api_key }),
  verifyKey: (p: KeyProvider) => api.call<KeyInfo>('POST', `/keys/${p}/verify`),
  deleteKey: (p: KeyProvider) => api.call<void>('DELETE', `/keys/${p}`),
  capabilities: () => api.call<Capability[]>('GET', '/capabilities'),
  conversations: () => api.call<Conversation[]>('GET', '/conversations'),
  messages: (id: string) => api.call<ChatMsg[]>('GET', `/conversations/${id}/messages`),
  deleteConversation: (id: string) => api.call<void>('DELETE', `/conversations/${id}`),
  feedback: (id: string, value: 1 | -1 | 0) =>
    api.call<void>('POST', `/messages/${id}/feedback`, { value }),
  modelStatus: () =>
    api.call<{ routing_mode: RoutingMode; providers: ProviderStatus[] }>('GET', '/models/status'),
  modelUsage: (days = 7) =>
    api.call<{ days: number; models: UsageRow[]; estimated_cost_total: number }>(
      'GET',
      `/models/usage?days=${days}`,
    ),
  modelHistory: (limit = 50) => api.call<HistoryRow[]>('GET', `/models/history?limit=${limit}`),
}

export const PROVIDER_LABEL: Record<string, string> = {
  anthropic: 'Claude',
  gemini: 'Gemini',
  openai: 'OpenAI',
  picovoice: 'Picovoice',
  elevenlabs: 'ElevenLabs',
}
