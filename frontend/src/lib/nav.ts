export interface NavItem {
  label: string
  to?: string
  /** Phase in which the section becomes available. Shown instead of a fake link. */
  phase?: number
}

export const NAV: NavItem[] = [
  { label: 'Home', to: '/' },
  { label: 'Conversations', to: '/conversations' },
  { label: 'Memory', to: '/memory' },
  { label: 'Tasks', to: '/tasks' },
  { label: 'Reminders', to: '/reminders' },
  { label: 'Connected services', to: '/services' },
  { label: 'Model manager', to: '/models' },
  { label: 'Settings', to: '/settings' },
  { label: 'Devices', to: '/devices' },
  { label: 'Privacy & security', to: '/security' },
]
