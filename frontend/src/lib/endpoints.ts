/** Typed wrappers for the MIRA REST API. */
import { api } from './api'

export type Gender = 'feminine' | 'masculine' | 'neutral'
export type RoutingMode = 'auto' | 'claude' | 'gemini'
export type KeyProvider = 'anthropic' | 'gemini' | 'openai' | 'elevenlabs'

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
  provider: 'auto' | 'browser' | 'local' | 'openai' | 'gemini' | 'elevenlabs' | 'pack'
  voice_id: string | null
  stt_provider: 'auto' | 'browser' | 'local' | 'openai' | 'gemini'
  speed: number
  style: string | null
  gender: Gender
  input_device: string | null
  output_device: string | null
  auto_speak: boolean
}

export interface WakePrefs {
  enabled: boolean
  /** openWakeWord model: built-in id (e.g. "hey_jarvis") or an uploaded custom model id. */
  model: string
  threshold: number
  listen_timeout_s: number
}

export interface PrivacyPrefs {
  memory_enabled: boolean
  confirm_memories: boolean
  /** In tasks, also ask before opening apps or links and saving memories (file changes always ask). */
  confirm_all_actions: boolean
  vault_enabled: boolean
  vault_path: string | null
}

export interface Settings {
  assistant_name: string
  routing_mode: RoutingMode
  persona: Persona
  voice: VoicePrefs
  wake: WakePrefs
  models: { claude_model: string | null; gemini_model: string | null }
  privacy: PrivacyPrefs
}

export interface KeyInfo {
  provider: KeyProvider
  configured: boolean
  key_hint: string | null
  verified_at: string | null
  last_error: string | null
  available_models: string[]
  verification: 'verified' | 'unverified' | 'failed' | 'none'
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

export type MemoryCategory =
  | 'preference'
  | 'project'
  | 'fact'
  | 'plan'
  | 'command'
  | 'style'
  | 'session'

export interface MemoryItem {
  id: string
  category: MemoryCategory
  content: string
  importance: number
  status: 'active' | 'pending'
  source: 'explicit' | 'extracted' | 'manual' | 'merged'
  created_at: string
  updated_at: string
  expires_at: string | null
  source_message_id: string | null
  has_embedding: boolean
}

export interface VaultSyncResult {
  written: number
  imported: number
  updated: number
  deleted_notes: number
  deleted_memories: number
  skipped: string[]
}

export interface VaultStatus {
  enabled: boolean
  path: string | null
  roots: string[]
  status: { ok: boolean; error?: string; path?: string; last?: VaultSyncResult } | null
  error: string | null
}

export interface VoiceInfo {
  id: string
  label: string
  provider: string
  gender: 'feminine' | 'masculine' | 'neutral' | 'unknown'
  description: string | null
}

export interface VoiceProviderInfo {
  voices: VoiceInfo[]
  unavailable?: string | null
  note?: string
  model?: string
  piper_available?: boolean
  stt?: { available: boolean; model: string; reason: string | null }
}

export interface VoiceCatalog {
  styles: { id: string; label: string }[]
  providers: Record<'openai' | 'gemini' | 'elevenlabs' | 'local' | 'pack', VoiceProviderInfo>
}

export interface VoicePackInfo {
  id: string
  name: string
  engine: string
  gender: string
  size_bytes: number
  real_person: boolean
  license: string | null
  created_at: string
}

export interface WakeModels {
  engine: 'openwakeword'
  runtime_ready: boolean
  builtin: { id: string; phrase: string; available: boolean }[]
  custom: { id: string; phrase: string; created_at: string }[]
  license_note: string
}

export type TaskStatus =
  | 'pending'
  | 'running'
  | 'awaiting_approval'
  | 'completed'
  | 'failed'
  | 'cancelled'

export interface TaskStepInfo {
  id: string
  seq: number
  tool: string
  args: Record<string, unknown>
  risk: 'read' | 'write' | 'consequential'
  status: 'queued' | 'pending_approval' | 'running' | 'succeeded' | 'failed' | 'declined' | 'skipped'
  result: Record<string, unknown> | null
  started_at: string
  finished_at: string | null
}

export interface ApprovalInfo {
  id: string
  task_id: string
  step_id: string | null
  /** Plain-language description of the action, written by the server. */
  action: string
  details: { tool?: string; args?: Record<string, unknown>; risk?: string } | null
  status: 'pending' | 'approved' | 'denied' | 'expired'
  requested_at: string
  resolved_at: string | null
}

export interface TaskInfo {
  id: string
  task_name: string
  description: string | null
  status: TaskStatus
  created_at: string
  updated_at: string
  completed_at: string | null
  final: string | null
  error: string | null
  steps: TaskStepInfo[]
  approvals: ApprovalInfo[]
}

export interface AgentInfo {
  name: string
  device_id: string | null
  tools: string[]
  info: Record<string, unknown>
}

export type Repeat = 'daily' | 'weekdays' | 'weekly'

export interface Reminder {
  id: string
  text: string
  due_at: string
  timezone: string
  repeat: Repeat | null
  status: 'scheduled' | 'done' | 'missed' | 'cancelled'
  source: 'manual' | 'task'
  fired_at: string | null
  acknowledged_at: string | null
  created_at: string | null
}

export interface IntegrationStatus {
  provider: 'google' | 'microsoft'
  label: string
  features: string[]
  client_configured: boolean
  client_id_hint: string | null
  status: 'disconnected' | 'connected' | 'error' | 'expired'
  account: string | null
  scopes: string[]
  last_error: string | null
  redirect_uri: string
  console_url: string
  requested_scopes: string[]
}

export interface MemoryInput {
  content: string
  category: MemoryCategory
  importance?: number
  ttl_days?: number | null
}

/** The browser's IANA time zone, e.g. "Asia/Kolkata". */
export function localZone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
  } catch {
    return 'UTC'
  }
}

const q = (params: Record<string, string | undefined>) => {
  const s = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) if (v) s.set(k, v)
  const str = s.toString()
  return str ? `?${str}` : ''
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

  memories: (f: { q?: string; category?: string; status?: string } = {}) =>
    api.call<MemoryItem[]>('GET', `/memories${q(f)}`),
  searchMemories: (text: string) =>
    api.call<MemoryItem[]>('GET', `/memories/search${q({ q: text })}`),
  addMemory: (m: MemoryInput) => api.call<MemoryItem>('POST', '/memories', m),
  editMemory: (id: string, patch: Partial<MemoryInput> & { clear_expiry?: boolean }) =>
    api.call<MemoryItem>('PATCH', `/memories/${id}`, patch),
  approveMemory: (id: string) => api.call<MemoryItem>('POST', `/memories/${id}/approve`),
  deleteMemory: (id: string) => api.call<void>('DELETE', `/memories/${id}`),
  deleteAllMemories: () =>
    api.call<{ deleted: number }>('DELETE', '/memories?confirm=delete-all-memories'),
  consolidateMemories: () =>
    api.call<{ expired: number; merged: number }>('POST', '/memories/consolidate'),
  exportMemories: () => api.call<unknown>('GET', '/memories/export'),
  vaultStatus: () => api.call<VaultStatus>('GET', '/memories/vault'),
  syncVault: () => api.call<VaultSyncResult>('POST', '/memories/vault/sync'),

  voices: () => api.call<VoiceCatalog>('GET', '/voice/voices'),
  packs: () => api.call<VoicePackInfo[]>('GET', '/voice/packs'),
  uploadPack: (form: FormData) => api.upload<VoicePackInfo>('/voice/packs', form),
  deletePack: (id: string) => api.call<void>('DELETE', `/voice/packs/${id}`),

  tasks: () => api.call<TaskInfo[]>('GET', '/tasks'),
  task: (id: string) => api.call<TaskInfo>('GET', `/tasks/${id}`),
  createTask: (request: string, idempotency_key: string) =>
    api.call<TaskInfo>('POST', '/tasks', { request, idempotency_key, timezone: localZone() }),
  cancelTask: (id: string) => api.call<TaskInfo>('POST', `/tasks/${id}/cancel`),
  approvals: () => api.call<ApprovalInfo[]>('GET', '/approvals'),
  decide: (id: string, approve: boolean) =>
    api.call<TaskInfo>('POST', `/approvals/${id}`, { approve }),
  agents: () => api.call<AgentInfo[]>('GET', '/agents'),

  reminders: (includePast = false) =>
    api.call<Reminder[]>('GET', `/reminders${includePast ? '?include_past=true' : ''}`),
  reminderAlerts: () => api.call<Reminder[]>('GET', '/reminders/alerts'),
  addReminder: (r: { text: string; due_at: string; timezone: string; repeat: Repeat | null }) =>
    api.call<Reminder>('POST', '/reminders', r),
  cancelReminder: (id: string) => api.call<Reminder>('DELETE', `/reminders/${id}`),
  ackReminder: (id: string) => api.call<Reminder>('POST', `/reminders/${id}/ack`),

  integrations: () => api.call<IntegrationStatus[]>('GET', '/integrations'),
  saveIntegrationClient: (p: string, client_id: string, client_secret: string) =>
    api.call<IntegrationStatus[]>('PUT', `/integrations/${p}/client`, { client_id, client_secret }),
  authorizeIntegration: (p: string) =>
    api.call<{ url: string }>('POST', `/integrations/${p}/authorize`),
  disconnectIntegration: (p: string, forgetApp = false) =>
    api.call<IntegrationStatus[]>(
      'DELETE',
      `/integrations/${p}${forgetApp ? '?forget_app=true' : ''}`,
    ),

  wakeModels: () => api.call<WakeModels>('GET', '/wake/models'),
  uploadWakeModel: (form: FormData) => api.upload<{ id: string; phrase: string }>('/wake/models', form),
  deleteWakeModel: (id: string) => api.call<void>('DELETE', `/wake/models/${id}`),
  wakeRuntimeFile: (name: 'melspectrogram' | 'embedding_model') =>
    api.blob('GET', `/wake/runtime/${name}.onnx`),
  wakeModelFile: (id: string) => api.blob('GET', `/wake/models/${encodeURIComponent(id)}/file`),
}

export const PROVIDER_LABEL: Record<string, string> = {
  anthropic: 'Claude',
  gemini: 'Gemini',
  openai: 'OpenAI',
  local: 'Built-in model (free)',
  elevenlabs: 'ElevenLabs',
}
