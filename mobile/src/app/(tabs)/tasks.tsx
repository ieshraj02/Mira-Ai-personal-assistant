/**
 * Tasks from the phone: start one, and approve or decline steps waiting for you (for example a
 * file delete on your PC or an email about to be sent). Everything else is shown read-only.
 */
import { useCallback, useEffect, useRef, useState } from 'react'
import { Pressable, RefreshControl, ScrollView, Text, View } from 'react-native'
import { Button, C, Card, ErrorText, Field, Muted, Pill, s } from '../../components/ui'
import { ApiError } from '../../lib/api'
import { useConn, useSession } from '../../lib/session'
import type { ApprovalInfo, TaskInfo, TaskStatus } from '../../lib/types'

const STATUS: Record<TaskStatus, [string, string]> = {
  pending: ['Queued', C.mist],
  running: ['Working', C.cyan],
  awaiting_approval: ['Needs you', C.amber],
  completed: ['Done', C.ok],
  failed: ['Failed', C.danger],
  cancelled: ['Cancelled', C.mist],
}

function newKey() {
  return `m${Date.now().toString(36)}${Math.random().toString(36).slice(2, 10)}`
}

export default function Tasks() {
  const { ep, rt } = useConn()
  const { can, capabilities, reload } = useSession()
  const [tasks, setTasks] = useState<TaskInfo[]>([])
  const [approvals, setApprovals] = useState<ApprovalInfo[]>([])
  const [open, setOpen] = useState<TaskInfo | null>(null)
  const openId = useRef<string | null>(null)
  useEffect(() => {
    openId.current = open?.id ?? null
  }, [open])
  const [request, setRequest] = useState('')
  const [busy, setBusy] = useState(false)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async () => {
    const [t, a] = await Promise.all([ep.tasks(), ep.approvals()])
    setTasks(t)
    setApprovals(a)
  }, [ep])

  useEffect(() => {
    void load().catch((e: unknown) => setError(e instanceof ApiError ? e.message : 'Could not load tasks.'))
    return rt.subscribe((ev) => {
      if (ev.type === 'sync' && ev.entity === 'task') {
        void load().catch(() => {})
        if (openId.current && ev.id === openId.current)
          void ep.task(openId.current).then(setOpen).catch(() => {})
      }
    })
  }, [rt, ep, load])

  async function start() {
    setBusy(true)
    setError(null)
    try {
      const t = await ep.createTask(request.trim(), newKey())
      setRequest('')
      setOpen(t)
      await load()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Could not start the task.')
    } finally {
      setBusy(false)
    }
  }

  async function decide(a: ApprovalInfo, approve: boolean) {
    setError(null)
    setApprovals((x) => x.filter((y) => y.id !== a.id))
    try {
      const t = await ep.decide(a.id, approve)
      if (open?.id === t.id) setOpen(t)
      await load()
      await reload()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'That did not go through.')
      await load().catch(() => {})
    }
  }

  const reason = capabilities.find((c) => c.id === 'tasks')?.reason

  return (
    <ScrollView
      style={s.screen}
      contentContainerStyle={s.content}
      keyboardShouldPersistTaps="handled"
      refreshControl={
        <RefreshControl
          refreshing={refreshing}
          tintColor={C.cyan}
          onRefresh={() => {
            setRefreshing(true)
            void load().finally(() => setRefreshing(false))
          }}
        />
      }
    >
      <ErrorText>{error}</ErrorText>
      {approvals.map((a) => (
        <Card key={a.id} style={{ borderColor: C.amber }}>
          <Text style={{ color: C.amber, fontSize: 11, letterSpacing: 1 }}>APPROVAL NEEDED</Text>
          <Text style={[s.text, { marginVertical: 8 }]}>{a.action}</Text>
          {a.details?.tool === 'send_email' && typeof a.details.args?.body === 'string' ? (
            <Text style={[s.muted, { marginBottom: 8 }]} numberOfLines={8}>
              {a.details.args.body}
            </Text>
          ) : null}
          <View style={s.row}>
            <View style={{ flex: 1 }}>
              <Button label="Approve" onPress={() => void decide(a, true)} />
            </View>
            <View style={{ flex: 1 }}>
              <Button label="Decline" kind="ghost" onPress={() => void decide(a, false)} />
            </View>
          </View>
        </Card>
      ))}

      <Card title="New task">
        {can('tasks') ? null : <Muted>{reason ?? 'Tasks are not available.'}</Muted>}
        <Field
          label="What should be done?"
          value={request}
          onChangeText={setRequest}
          placeholder="e.g. Add lunch with Sam on Friday at 1 to my calendar"
          multiline
          editable={can('tasks') && !busy}
        />
        <Button label="Start" onPress={() => void start()} busy={busy} disabled={!can('tasks') || request.trim().length < 3} />
      </Card>

      {open ? (
        <Card title={open.task_name}>
          <Pill text={STATUS[open.status][0]} color={STATUS[open.status][1]} />
          {open.steps.map((st) => (
            <Text key={st.id} style={[s.muted, { marginTop: 6 }]}>
              {st.status === 'succeeded' ? '✓' : st.status === 'failed' ? '✕' : st.status === 'pending_approval' ? '?' : '·'}{' '}
              {st.tool.replace(/_/g, ' ')}
              {st.result && st.result.ok === false ? ` (${String(st.result.error).slice(0, 120)})` : ''}
            </Text>
          ))}
          {open.final ? <Text style={[s.text, { marginTop: 10 }]}>{open.final}</Text> : null}
          <ErrorText>{open.error}</ErrorText>
        </Card>
      ) : null}

      <Text style={[s.text, { marginTop: 8 }]}>Recent</Text>
      {tasks.length === 0 ? <Muted>No tasks yet.</Muted> : null}
      {tasks.map((t) => (
        <Pressable
          key={t.id}
          accessibilityRole="button"
          onPress={() => void ep.task(t.id).then(setOpen).catch(() => {})}
          style={[s.card, { padding: 12 }]}
        >
          <Text style={s.text} numberOfLines={2}>
            {t.task_name}
          </Text>
          <View style={[s.row, { marginTop: 6, justifyContent: 'space-between' }]}>
            <Pill text={STATUS[t.status][0]} color={STATUS[t.status][1]} />
            <Text style={{ color: C.mist, fontSize: 12 }}>{new Date(t.created_at).toLocaleString()}</Text>
          </View>
        </Pressable>
      ))}
    </ScrollView>
  )
}
