/**
 * Computer and productivity tasks: ask for something, watch each step, approve risky ones.
 * Every step the assistant takes is listed with what it did and what it found, so nothing
 * happens out of sight. Creating, moving or deleting files always waits for your yes.
 */
import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ApiError } from '../lib/api'
import {
  endpoints,
  type AgentInfo,
  type ApprovalInfo,
  type TaskInfo,
  type TaskStatus,
  type TaskStepInfo,
} from '../lib/endpoints'
import { useSession } from '../lib/session'
import { buttonCls, Card, ghostCls, inputCls } from '../components/ui'

const STATUS_LABEL: Record<TaskStatus, string> = {
  pending: 'Queued',
  running: 'Working',
  awaiting_approval: 'Needs your approval',
  completed: 'Done',
  failed: 'Failed',
  cancelled: 'Cancelled',
}

const STATUS_STYLE: Record<TaskStatus, string> = {
  pending: 'bg-white/10 text-mist',
  running: 'bg-cyan/15 text-cyan',
  awaiting_approval: 'bg-amber-400/15 text-amber-300',
  completed: 'bg-ok/15 text-ok',
  failed: 'bg-danger/15 text-danger',
  cancelled: 'bg-white/10 text-mist',
}

const STEP_ICON: Record<TaskStepInfo['status'], string> = {
  queued: '○',
  pending_approval: '?',
  running: '…',
  succeeded: '✓',
  failed: '✕',
  declined: '–',
  skipped: '–',
}

const TOOL_LABEL: Record<string, string> = {
  current_time: 'Checked the time',
  remember: 'Saved a memory',
  list_allowed: 'Checked what the computer allows',
  list_files: 'Listed a folder',
  read_file: 'Read a file',
  write_file: 'Wrote a file',
  move_file: 'Moved a file',
  delete_file: 'Moved a file to the Recycle Bin',
  open_app: 'Opened an app',
  open_url: 'Opened a link',
  read_web_page: 'Read a web page',
  create_reminder: 'Set a reminder',
  list_reminders: 'Checked reminders',
  cancel_reminder: 'Cancelled a reminder',
  calendar_events: 'Checked the calendar',
  create_event: 'Added a calendar event',
  search_email: 'Searched email',
  read_email: 'Read an email',
  draft_email: 'Saved an email draft',
  send_email: 'Sent an email',
}

const ACTIVE: TaskStatus[] = ['pending', 'running', 'awaiting_approval']

function message(e: unknown, fallback: string) {
  return e instanceof ApiError ? e.message : fallback
}

export function TasksPage() {
  const { id } = useParams()
  const navigate = useNavigate()
  const { rt, can, capabilities } = useSession()
  const [tasks, setTasks] = useState<TaskInfo[]>([])
  const [agents, setAgents] = useState<AgentInfo[] | null>(null)
  const [detail, setDetail] = useState<TaskInfo | null>(null)
  const [request, setRequest] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)

  const loadList = useCallback(async () => setTasks(await endpoints.tasks()), [])
  const loadAgents = useCallback(async () => setAgents(await endpoints.agents()), [])
  const loadDetail = useCallback(async () => {
    if (id) setDetail(await endpoints.task(id))
  }, [id])

  useEffect(() => {
    void loadList().catch((e: unknown) => setErr(message(e, 'Could not load tasks.')))
    void loadAgents().catch(() => setAgents([]))
  }, [loadList, loadAgents])

  useEffect(() => {
    void loadDetail().catch((e: unknown) => setErr(message(e, 'Could not load the task.')))
  }, [loadDetail])

  useEffect(() => {
    return rt.subscribe((ev) => {
      if (ev.type !== 'sync') return
      if (ev.entity === 'task') {
        void loadList().catch(() => {})
        if (ev.id === id) void loadDetail().catch(() => {})
      }
      if (ev.entity === 'agents') void loadAgents().catch(() => {})
    })
  }, [rt, id, loadList, loadDetail, loadAgents])

  // A slow refresh while something is in progress, in case a sync event was missed.
  const anyActive = tasks.some((t) => ACTIVE.includes(t.status))
  useEffect(() => {
    if (!anyActive) return
    const t = setInterval(() => {
      void loadList().catch(() => {})
      void loadDetail().catch(() => {})
      void loadAgents().catch(() => {})
    }, 5000)
    return () => clearInterval(t)
  }, [anyActive, loadList, loadDetail, loadAgents])

  const tasksCap = capabilities.find((c) => c.id === 'tasks')
  const allowed = can('tasks')

  async function submit() {
    const text = request.trim()
    if (text.length < 3) return
    setBusy(true)
    setErr(null)
    try {
      const t = await endpoints.createTask(text, crypto.randomUUID())
      setRequest('')
      await loadList()
      navigate(`/tasks/${t.id}`)
    } catch (e) {
      setErr(message(e, 'Could not start the task.'))
    } finally {
      setBusy(false)
    }
  }

  async function act(fn: () => Promise<TaskInfo>) {
    setErr(null)
    try {
      setDetail(await fn())
      await loadList()
    } catch (e) {
      setErr(message(e, 'That did not work.'))
      await loadDetail().catch(() => {})
    }
  }

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <header>
        <h1 className="font-display text-2xl font-light">Tasks</h1>
        <p className="mt-1 text-sm text-mist">
          Ask for something to be done on your computer, like tidying a folder or summarising a
          file. Each step is shown below. Creating, moving or deleting files always waits for your
          approval.
        </p>
      </header>

      {err && (
        <p role="alert" className="text-sm text-danger">
          {err}
        </p>
      )}

      <Card
        title="New task"
        description={
          allowed ? undefined : (tasksCap?.reason ?? 'Tasks are not available right now.')
        }
      >
        <form
          className="flex flex-col gap-3 sm:flex-row"
          onSubmit={(e) => {
            e.preventDefault()
            void submit()
          }}
        >
          <label className="sr-only" htmlFor="task-request">
            What should be done?
          </label>
          <textarea
            id="task-request"
            rows={2}
            className={inputCls}
            placeholder="e.g. Move the PDFs in Downloads into Documents/Invoices"
            value={request}
            maxLength={4000}
            disabled={!allowed || busy}
            onChange={(e) => setRequest(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault()
                void submit()
              }
            }}
          />
          <button
            type="submit"
            className={`${buttonCls} shrink-0 self-start`}
            disabled={!allowed || busy || request.trim().length < 3}
          >
            {busy ? 'Starting…' : 'Start'}
          </button>
        </form>
        <AgentStatus agents={agents} />
      </Card>

      <div className="grid gap-6 md:grid-cols-[18rem_1fr]">
        <nav aria-label="Tasks" className="space-y-2">
          {tasks.length === 0 && <p className="text-sm text-mist">No tasks yet.</p>}
          {tasks.map((t) => (
            <Link
              key={t.id}
              to={`/tasks/${t.id}`}
              className={`glass block rounded-xl px-3 py-2 text-sm hover:border-cyan ${
                t.id === id ? 'border-cyan' : ''
              }`}
            >
              <div className="truncate text-frost">{t.task_name}</div>
              <div className="mt-1 flex items-center justify-between gap-2 text-xs text-mist">
                <StatusPill status={t.status} />
                <span className="truncate">
                  {new Date(t.created_at).toLocaleString([], {
                    dateStyle: 'short',
                    timeStyle: 'short',
                  })}
                </span>
              </div>
            </Link>
          ))}
        </nav>
        <section aria-live="polite" className="min-w-0">
          {detail && detail.id === id ? (
            <TaskDetail
              task={detail}
              onDecide={(a, approve) => void act(() => endpoints.decide(a.id, approve))}
              onCancel={() => void act(() => endpoints.cancelTask(detail.id))}
            />
          ) : (
            <p className="text-sm text-mist">Pick a task to see its steps.</p>
          )}
        </section>
      </div>
    </div>
  )
}

function StatusPill({ status }: { status: TaskStatus }) {
  return (
    <span
      className={`whitespace-nowrap rounded px-1.5 py-0.5 text-[10px] uppercase tracking-wider ${STATUS_STYLE[status]}`}
    >
      {STATUS_LABEL[status]}
    </span>
  )
}

function AgentStatus({ agents }: { agents: AgentInfo[] | null }) {
  if (agents === null) return null
  if (agents.length === 0)
    return (
      <p className="mt-3 text-xs text-mist">
        No computer is connected, so only tasks that don't touch files or apps can run. Install and
        start the MIRA desktop agent on your PC to allow file and app tasks.
      </p>
    )
  return (
    <ul className="mt-3 flex flex-wrap gap-2 text-xs">
      {agents.map((a) => (
        <li
          key={a.device_id ?? a.name}
          className="flex items-center gap-2 rounded-full border border-line px-2.5 py-1 text-frost/90"
        >
          <span className="h-2 w-2 rounded-full bg-ok" />
          {a.name} connected · {a.tools.length} tools
        </li>
      ))}
    </ul>
  )
}

function TaskDetail({
  task,
  onDecide,
  onCancel,
}: {
  task: TaskInfo
  onDecide: (a: ApprovalInfo, approve: boolean) => void
  onCancel: () => void
}) {
  const pending = useMemo(() => task.approvals.filter((a) => a.status === 'pending'), [task])
  const active = ACTIVE.includes(task.status)
  return (
    <div className="min-w-0 space-y-4">
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <h2 className="font-display text-lg font-light">{task.task_name}</h2>
          {task.description && task.description !== task.task_name && (
            <p className="mt-1 whitespace-pre-wrap text-sm text-mist">{task.description}</p>
          )}
        </div>
        <div className="flex shrink-0 items-center gap-3">
          <StatusPill status={task.status} />
          {active && (
            <button type="button" className={ghostCls} onClick={onCancel}>
              Stop
            </button>
          )}
        </div>
      </div>

      {pending.map((a) => (
        <ApprovalCard key={a.id} approval={a} onDecide={onDecide} />
      ))}

      <ol className="space-y-2" aria-label="Steps">
        {task.steps.length === 0 && active && (
          <li className="text-sm text-mist">Planning the first step…</li>
        )}
        {task.steps.map((s) => (
          <StepRow key={s.id} step={s} />
        ))}
      </ol>

      {task.final && (
        <div className="glass rounded-xl p-4">
          <div className="text-xs uppercase tracking-wider text-mist">Result</div>
          <p className="mt-1 whitespace-pre-wrap text-sm text-frost">{task.final}</p>
        </div>
      )}
      {task.error && (
        <p role="alert" className="text-sm text-danger">
          {task.error}
        </p>
      )}
    </div>
  )
}

function ApprovalCard({
  approval,
  onDecide,
}: {
  approval: ApprovalInfo
  onDecide: (a: ApprovalInfo, approve: boolean) => void
}) {
  const [sent, setSent] = useState(false)
  const args = approval.details?.args
  const isEmail = approval.details?.tool === 'send_email'
  const content = isEmail ? args?.body : args?.content
  return (
    <div
      role="group"
      aria-label="Approval needed"
      className="rounded-xl border border-amber-400/40 bg-amber-400/5 p-4"
    >
      <div className="text-xs uppercase tracking-wider text-amber-300">Approval needed</div>
      <p className="mt-1 text-sm break-words text-frost">{approval.action}</p>
      {typeof content === 'string' && (
        <details className="mt-2 text-xs text-mist">
          <summary className="cursor-pointer">
            {isEmail ? 'Show the email' : 'Show what will be written'}
          </summary>
          <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap rounded-lg bg-void/60 p-3">
            {content}
          </pre>
        </details>
      )}
      <div className="mt-3 flex gap-2">
        <button
          type="button"
          className={buttonCls}
          disabled={sent}
          onClick={() => {
            setSent(true)
            onDecide(approval, true)
          }}
        >
          Approve
        </button>
        <button
          type="button"
          className={ghostCls}
          disabled={sent}
          onClick={() => {
            setSent(true)
            onDecide(approval, false)
          }}
        >
          Decline
        </button>
      </div>
    </div>
  )
}

function summarise(step: TaskStepInfo): string | null {
  const r = step.result
  if (!r) return null
  if (r.ok === false && typeof r.error === 'string') return r.error
  const data = (r.result ?? {}) as Record<string, unknown>
  if (Array.isArray(data.entries)) return `${data.entries.length} items`
  if (typeof data.verified === 'boolean') return data.verified ? 'Checked afterwards: done' : null
  if (typeof data.title === 'string') return data.title
  return null
}

function StepRow({ step }: { step: TaskStepInfo }) {
  const target =
    (step.args.path as string | undefined) ??
    (step.args.source as string | undefined) ??
    (step.args.name as string | undefined) ??
    (step.args.url as string | undefined)
  const note = summarise(step)
  const failed = step.status === 'failed'
  return (
    <li className="glass flex gap-3 rounded-xl px-3 py-2 text-sm">
      <span
        aria-hidden="true"
        className={`w-4 shrink-0 text-center ${
          failed ? 'text-danger' : step.status === 'succeeded' ? 'text-ok' : 'text-mist'
        }`}
      >
        {STEP_ICON[step.status]}
      </span>
      <div className="min-w-0 flex-1">
        <div className="flex min-w-0 flex-wrap items-baseline gap-x-2">
          <span className="text-frost">{TOOL_LABEL[step.tool] ?? step.tool}</span>
          {target && (
            <span className="block max-w-full min-w-0 truncate text-xs text-mist" title={target}>
              {target}
            </span>
          )}
          <span className="sr-only">({step.status.replace('_', ' ')})</span>
        </div>
        {note && <div className={`text-xs ${failed ? 'text-danger' : 'text-mist'}`}>{note}</div>}
      </div>
      {step.risk === 'consequential' && (
        <span className="self-start rounded border border-line px-1.5 text-[10px] uppercase text-mist">
          asks first
        </span>
      )}
    </li>
  )
}
