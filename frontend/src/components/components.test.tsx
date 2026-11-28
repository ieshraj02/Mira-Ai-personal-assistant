import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import { Orb } from './Orb'
import { Shell } from './Shell'

vi.mock('../lib/auth', () => ({
  useAuth: () => ({ user: { username: 'esh' }, logout: vi.fn() }),
}))

describe('Orb', () => {
  it('exposes its state accessibly', () => {
    render(<Orb state="awaiting_approval" />)
    expect(screen.getByRole('img')).toHaveAccessibleName('MIRA is waiting for your approval')
  })
})

describe('Shell navigation', () => {
  it('links to every section', () => {
    render(
      <MemoryRouter>
        <Shell link="online" />
      </MemoryRouter>,
    )
    const nav = screen.getByRole('navigation', { name: 'Main' })
    const links = Array.from(nav.querySelectorAll('a')).map((a) => a.textContent)
    expect(links).toEqual([
      'Home',
      'Conversations',
      'Memory',
      'Tasks',
      'Reminders',
      'Connected services',
      'Model manager',
      'Settings',
      'Devices',
      'Privacy & security',
    ])
  })
})
