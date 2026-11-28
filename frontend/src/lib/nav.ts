export interface NavItem {
  label: string
  to?: string
  /** Phase in which the section becomes available. Shown instead of a fake link. */
  phase?: number
}

export const NAV: NavItem[] = [
  { label: 'Home', to: '/' },
  { label: 'Conversations', phase: 2 },
  { label: 'Memory', phase: 3 },
  { label: 'Tasks', phase: 6 },
  { label: 'Connected services', phase: 7 },
  { label: 'Model manager', phase: 2 },
  { label: 'Voice', phase: 4 },
  { label: 'Personality', phase: 3 },
  { label: 'Devices', to: '/devices' },
  { label: 'Privacy & security', to: '/security' },
]

