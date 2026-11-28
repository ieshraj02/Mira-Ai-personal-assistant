export type AssistantState =
  | 'idle'
  | 'listening'
  | 'processing'
  | 'speaking'
  | 'executing'
  | 'awaiting_approval'
  | 'error'

export const PALETTE: Record<AssistantState, [string, string, string]> = {
  idle: ['#a5f3fc', '#22d3ee', '#4f46e5'],
  listening: ['#cffafe', '#22d3ee', '#0ea5e9'],
  processing: ['#ddd6fe', '#8b5cf6', '#3b82f6'],
  speaking: ['#e0f2fe', '#38bdf8', '#8b5cf6'],
  executing: ['#c7d2fe', '#6366f1', '#22d3ee'],
  awaiting_approval: ['#fef3c7', '#f59e0b', '#8b5cf6'],
  error: ['#fecdd3', '#f43f5e', '#7f1d1d'],
}

export const STATE_LABEL: Record<AssistantState, string> = {
  idle: 'Idle',
  listening: 'Listening',
  processing: 'Thinking',
  speaking: 'Speaking',
  executing: 'Working on it',
  awaiting_approval: 'Waiting for your approval',
  error: 'Something went wrong',
}

