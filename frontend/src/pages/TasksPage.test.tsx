import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { TaskInfo } from '../lib/endpoints'
import { TasksPage } from './TasksPage'

const task = (over: Partial<TaskInfo> = {}): TaskInfo => ({
  id: 't1',
  task_name: 'Tidy downloads',
  description: 'Tidy downloads',
  status: 'awaiting_approval',
  created_at: '2026-11-28T10:00:00Z',
  updated_at: '2026-11-28T10:00:00Z',
  completed_at: null,
  final: null,
  error: null,
  steps: [
    {
      id: 's1',
      seq: 0,
      tool: 'list_files',
      args: { path: 'C:/Users/me/Downloads' },
      risk: 'read',
      status: 'succeeded',
      result: { ok: true, result: { entries: [{}, {}, {}] } },
      started_at: '2026-11-28T10:00:01Z',
      finished_at: '2026-11-28T10:00:02Z',
    },
    {
      id: 's2',
      seq: 1,
      tool: 'delete_file',
      args: { path: 'C:/Users/me/Downloads/old.zip' },
      risk: 'consequential',
      status: 'pending_approval',
      result: null,
      started_at: '2026-11-28T10:00:03Z',
      finished_at: null,
    },
  ],
  approvals: [
    {
      id: 'a1',
      task_id: 't1',
      step_id: 's2',
      action: 'Move C:/Users/me/Downloads/old.zip to the Recycle Bin',
      details: null,
      status: 'pending',
      requested_at: '2026-11-28T10:00:03Z',
      resolved_at: null,
    },
  ],
  ...over,
})

const ep = vi.hoisted(() => ({
  tasks: vi.fn(),
  task: vi.fn(),
  agents: vi.fn(),
  decide: vi.fn(),
  cancelTask: vi.fn(),
  createTask: vi.fn(),
}))
let taskAllowed = true

vi.mock('../lib/endpoints', () => ({ endpoints: ep }))
vi.mock('../lib/session', () => ({
  useSession: () => ({
    rt: { subscribe: () => () => {} },
    can: () => taskAllowed,
    capabilities: [
      {
        id: 'tasks',
        label: 'Tasks',
        available: taskAllowed,
        reason: 'Task planning and tool use need a Claude key.',
      },
    ],
  }),
}))

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/tasks" element={<TasksPage />} />
        <Route path="/tasks/:id" element={<TasksPage />} />
      </Routes>
    </MemoryRouter>,
  )
}

describe('TasksPage', () => {
  afterEach(cleanup)
  beforeEach(() => {
    taskAllowed = true
    Object.values(ep).forEach((f) => f.mockReset())
    ep.tasks.mockResolvedValue([task()])
    ep.task.mockResolvedValue(task())
    ep.agents.mockResolvedValue([{ name: 'Desk PC', device_id: 'd1', tools: ['a', 'b'], info: {} }])
  })

  it('shows the steps and sends the approval', async () => {
    ep.decide.mockResolvedValue(
      task({
        status: 'running',
        approvals: [{ ...task().approvals[0], status: 'approved' }],
      }),
    )
    renderAt('/tasks/t1')
    expect(
      await screen.findByText('Move C:/Users/me/Downloads/old.zip to the Recycle Bin'),
    ).toBeInTheDocument()
    expect(screen.getByText('3 items')).toBeInTheDocument()
    expect(screen.getByText('Desk PC connected · 2 tools')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Approve' }))
    await waitFor(() => expect(ep.decide).toHaveBeenCalledWith('a1', true))
    await waitFor(() =>
      expect(screen.queryByRole('group', { name: 'Approval needed' })).not.toBeInTheDocument(),
    )
  })

  it('explains why tasks are off without a Claude key', async () => {
    taskAllowed = false
    ep.tasks.mockResolvedValue([])
    ep.agents.mockResolvedValue([])
    renderAt('/tasks')
    expect(
      await screen.findByText('Task planning and tool use need a Claude key.'),
    ).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Start' })).toBeDisabled()
    expect(screen.getByText(/No computer is connected/)).toBeInTheDocument()
  })
})
