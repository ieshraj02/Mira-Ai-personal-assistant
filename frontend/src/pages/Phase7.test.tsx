import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ReminderAlerts } from '../components/ReminderAlerts'
import type { IntegrationStatus } from '../lib/endpoints'
import { ServicesPage } from './ServicesPage'

type Listener = (ev: Record<string, unknown>) => void
const listeners = new Set<Listener>()
const emit = (ev: Record<string, unknown>) => act(() => listeners.forEach((l) => l(ev)))

const ep = vi.hoisted(() => ({
  reminderAlerts: vi.fn(),
  ackReminder: vi.fn(),
  integrations: vi.fn(),
  authorizeIntegration: vi.fn(),
  saveIntegrationClient: vi.fn(),
  disconnectIntegration: vi.fn(),
}))
vi.mock('../lib/endpoints', () => ({ endpoints: ep }))
vi.mock('../lib/voice/VoiceProvider', () => ({
  useVoice: () => ({ state: 'idle', speak: vi.fn() }),
}))
vi.mock('../lib/session', () => ({
  useSession: () => ({
    rt: {
      subscribe: (fn: Listener) => {
        listeners.add(fn)
        return () => listeners.delete(fn)
      },
    },
    link: 'online',
    settings: { voice: { auto_speak: false } },
    capabilities: [
      { id: 'tasks', available: true, reason: null },
      { id: 'calendar_mail', available: false, reason: 'Connect an account.' },
    ],
    reloadCapabilities: vi.fn().mockResolvedValue(undefined),
  }),
}))

const google = (over: Partial<IntegrationStatus> = {}): IntegrationStatus => ({
  provider: 'google',
  label: 'Google (Gmail and Google Calendar)',
  features: ['calendar', 'mail'],
  client_configured: false,
  client_id_hint: null,
  status: 'disconnected',
  account: null,
  scopes: [],
  last_error: null,
  redirect_uri: 'https://mira.example/api/v1/integrations/google/callback',
  console_url: 'https://console.cloud.google.com/apis/credentials',
  requested_scopes: [],
  ...over,
})

beforeEach(() => {
  listeners.clear()
  Object.values(ep).forEach((f) => f.mockReset())
  ep.reminderAlerts.mockResolvedValue([])
  ep.ackReminder.mockResolvedValue({})
})
afterEach(cleanup)

describe('ReminderAlerts', () => {
  it('shows missed reminders on load, new ones live, and dismisses everywhere', async () => {
    ep.reminderAlerts.mockResolvedValue([
      {
        id: 'r0',
        text: 'Water the plants',
        due_at: '2026-11-28T08:00:00Z',
        fired_at: '2026-11-28T08:00:00Z',
        status: 'missed',
      },
    ])
    render(<ReminderAlerts />)
    expect(await screen.findByText('Water the plants')).toBeInTheDocument()
    expect(screen.getByText(/Missed while offline/)).toBeInTheDocument()

    emit({
      type: 'reminder',
      id: 'r1',
      text: 'Call Mum',
      due_at: new Date().toISOString(),
      late: false,
    })
    expect(screen.getByText('Call Mum')).toBeInTheDocument()

    fireEvent.click(screen.getAllByRole('button', { name: 'Dismiss' })[0])
    await waitFor(() => expect(ep.ackReminder).toHaveBeenCalledWith('r1'))
    expect(screen.queryByText('Call Mum')).not.toBeInTheDocument()

    emit({ type: 'reminder.ack', id: 'r0' }) // dismissed on another device
    expect(screen.queryByText('Water the plants')).not.toBeInTheDocument()
  })
})

describe('ServicesPage', () => {
  it('walks through setup and starts sign-in', async () => {
    ep.integrations.mockResolvedValue([google()])
    ep.saveIntegrationClient.mockResolvedValue([
      google({ client_configured: true, client_id_hint: 'client-id-12' }),
    ])
    ep.authorizeIntegration.mockResolvedValue({
      url: 'https://accounts.google.com/o/oauth2/v2/auth?x=1',
    })
    const assign = vi.fn()
    vi.stubGlobal('location', { ...window.location, assign })

    render(
      <MemoryRouter initialEntries={['/services']}>
        <ServicesPage />
      </MemoryRouter>,
    )
    expect(
      await screen.findByText('https://mira.example/api/v1/integrations/google/callback'),
    ).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Client ID'), { target: { value: 'client-id-1234' } })
    fireEvent.change(screen.getByLabelText('Client secret'), { target: { value: 'secret-5678' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save app details' }))
    await waitFor(() =>
      expect(ep.saveIntegrationClient).toHaveBeenCalledWith(
        'google',
        'client-id-1234',
        'secret-5678',
      ),
    )
    fireEvent.click(await screen.findByRole('button', { name: 'Connect Google' }))
    await waitFor(() =>
      expect(assign).toHaveBeenCalledWith('https://accounts.google.com/o/oauth2/v2/auth?x=1'),
    )
    vi.unstubAllGlobals()
  })

  it('reports the result of the sign-in redirect', async () => {
    ep.integrations.mockResolvedValue([
      google({ client_configured: true, status: 'connected', account: 'esh@gmail.example' }),
    ])
    render(
      <MemoryRouter initialEntries={['/services?provider=google&connected=1']}>
        <ServicesPage />
      </MemoryRouter>,
    )
    expect(await screen.findByText('Google is connected.')).toBeInTheDocument()
    expect(await screen.findByText('Signed in as esh@gmail.example')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Disconnect' })).toBeInTheDocument()
  })
})
