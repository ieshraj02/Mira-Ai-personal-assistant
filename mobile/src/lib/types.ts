/** Shapes returned by the MIRA API (copied from frontend/src/lib/endpoints.ts). */

export type Gender = 'feminine' | 'masculine' | 'neutral'
export type RoutingMode = 'auto' | 'claude' | 'gemini'
export type Repeat = 'daily' | 'weekdays' | 'weekly'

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
  provider: 'browser' | 'local' | 'openai' | 'gemini' | 'elevenlabs' | 'pack'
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
