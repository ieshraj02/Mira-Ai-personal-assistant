import { describe, expect, it, jest, beforeEach } from '@jest/globals'
import { fireEvent, render, screen, waitFor } from '@testing-library/react-native'

const mockEp = {
  reminders: jest.fn<() => Promise<unknown[]>>(),
  addReminder: jest.fn<(r: unknown) => Promise<unknown>>(),
  cancelReminder: jest.fn<(id: string) => Promise<unknown>>(),
  patchSettings: jest.fn<(p: unknown) => Promise<unknown>>(),
}
const mockRt = { subscribe: jest.fn(() => () => {}) }
const mockReload = jest.fn(async () => {})
const mockSignOut = jest.fn(async () => {})
const mockSettings = { assistant_name: 'MIRA', routing_mode: 'auto' }

jest.mock('../src/lib/session', () => ({
  useConn: () => ({ ep: mockEp, rt: mockRt, server: 'http://192.168.1.5:8000' }),
  useSession: () => ({
    link: 'online',
    settings: mockSettings,
    capabilities: [
      { id: 'chat', label: 'Chat', available: true, reason: null },
      { id: 'tasks', label: 'Tasks', available: false, reason: 'Add a Claude key to run tasks.' },
    ],
    reload: mockReload,
    signOut: mockSignOut,
  }),
}))
jest.mock('../src/lib/notify', () => ({ setupNotifications: jest.fn(async () => true) }))
jest.mock('@react-native-community/datetimepicker', () => ({
  __esModule: true,
  default: () => null,
  DateTimePickerAndroid: { open: jest.fn() },
}))

import Reminders from '../src/app/(tabs)/reminders'
import SettingsScreen from '../src/app/(tabs)/settings'

beforeEach(() => {
  jest.clearAllMocks()
})

describe('Reminders screen', () => {
  it('lists reminders and adds one with the phone time zone', async () => {
    mockEp.reminders.mockResolvedValue([
      {
        id: 'r1',
        text: 'Call Mum',
        due_at: new Date(Date.now() + 3_600_000).toISOString(),
        timezone: 'UTC',
        repeat: 'daily',
        status: 'scheduled',
        source: 'manual',
        fired_at: null,
        acknowledged_at: null,
        created_at: null,
      },
    ])
    mockEp.addReminder.mockResolvedValue({})
    await render(<Reminders />)
    expect(await screen.findByText('Call Mum')).toBeTruthy()
    expect(screen.getByText(/· Every day/)).toBeTruthy()

    await fireEvent.changeText(screen.getByLabelText('Remind me to'), '  Water plants ')
    await fireEvent.press(screen.getByText('Every week'))
    await fireEvent.press(screen.getByLabelText('Add'))
    await waitFor(() => expect(mockEp.addReminder).toHaveBeenCalled())
    const body = mockEp.addReminder.mock.calls[0][0] as Record<string, string>
    expect(body.text).toBe('Water plants')
    expect(body.repeat).toBe('weekly')
    expect(typeof body.timezone).toBe('string')
    expect(new Date(body.due_at).getTime()).toBeGreaterThan(Date.now())
  })

  it('cancels a reminder', async () => {
    mockEp.reminders.mockResolvedValue([
      {
        id: 'r2',
        text: 'Gym',
        due_at: new Date(Date.now() + 3_600_000).toISOString(),
        timezone: 'UTC',
        repeat: null,
        status: 'scheduled',
        source: 'task',
        fired_at: null,
        acknowledged_at: null,
        created_at: null,
      },
    ])
    mockEp.cancelReminder.mockResolvedValue({})
    await render(<Reminders />)
    await fireEvent.press(await screen.findByLabelText('Cancel Gym'))
    await waitFor(() => expect(mockEp.cancelReminder).toHaveBeenCalledWith('r2'))
  })
})

describe('Settings screen', () => {
  it('shows the server, capabilities and saves the name', async () => {
    mockEp.patchSettings.mockResolvedValue({})
    await render(<SettingsScreen />)
    expect(screen.getByText('http://192.168.1.5:8000')).toBeTruthy()
    expect(screen.getByText('Add a Claude key to run tasks.')).toBeTruthy()
    await fireEvent.changeText(screen.getByLabelText('Name'), 'Nova')
    await fireEvent.press(screen.getByLabelText('Save name'))
    await waitFor(() => expect(mockEp.patchSettings).toHaveBeenCalledWith({ assistant_name: 'Nova' }))
    expect(mockReload).toHaveBeenCalled()
  })

  it('switches model routing and signs out', async () => {
    mockEp.patchSettings.mockResolvedValue({})
    await render(<SettingsScreen />)
    await fireEvent.press(screen.getByText('Gemini'))
    await waitFor(() => expect(mockEp.patchSettings).toHaveBeenCalledWith({ routing_mode: 'gemini' }))
    await fireEvent.press(screen.getByLabelText('Sign out'))
    expect(mockSignOut).toHaveBeenCalled()
  })
})
