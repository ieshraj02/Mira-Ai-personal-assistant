/**
 * Reminders on the phone: add one, see what's coming, cancel. They also become on-device
 * notifications (see ReminderBridge), so they fire even when the app is closed.
 */
import DateTimePicker, { DateTimePickerAndroid } from '@react-native-community/datetimepicker'
import { useCallback, useEffect, useState } from 'react'
import { Platform, Pressable, RefreshControl, ScrollView, Text, View } from 'react-native'
import { Button, C, Card, ErrorText, Field, Muted, s } from '../../components/ui'
import { ApiError } from '../../lib/api'
import { useConn } from '../../lib/session'
import { formatWhen, localZone } from '../../lib/time'
import type { Reminder, Repeat } from '../../lib/types'

const REPEAT: [Repeat | null, string][] = [
  [null, 'Once'],
  ['daily', 'Every day'],
  ['weekdays', 'Weekdays'],
  ['weekly', 'Every week'],
]

function inAnHour(): Date {
  const d = new Date(Date.now() + 60 * 60 * 1000)
  d.setSeconds(0, 0)
  return d
}

export default function Reminders() {
  const { ep, rt } = useConn()
  const [items, setItems] = useState<Reminder[]>([])
  const [text, setText] = useState('')
  const [when, setWhen] = useState(inAnHour)
  const [repeat, setRepeat] = useState<Repeat | null>(null)
  const [busy, setBusy] = useState(false)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async () => setItems(await ep.reminders()), [ep])
  useEffect(() => {
    void load().catch((e: unknown) => setError(e instanceof ApiError ? e.message : 'Could not load reminders.'))
    return rt.subscribe((ev) => {
      if (ev.type === 'sync' && ev.entity === 'reminders') void load().catch(() => {})
    })
  }, [rt, load])

  // Android shows the picker as a dialog: pick the date, then the time.
  function pickAndroid() {
    DateTimePickerAndroid.open({
      value: when,
      mode: 'date',
      minimumDate: new Date(),
      onValueChange: (_e, date) => {
        DateTimePickerAndroid.open({
          value: date,
          mode: 'time',
          onValueChange: (_e2, time) => {
            const d = new Date(date)
            d.setHours(time.getHours(), time.getMinutes(), 0, 0)
            setWhen(d)
          },
        })
      },
    })
  }

  async function add() {
    setBusy(true)
    setError(null)
    try {
      await ep.addReminder({ text: text.trim(), due_at: when.toISOString(), timezone: localZone(), repeat })
      setText('')
      setWhen(inAnHour())
      setRepeat(null)
      await load()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Could not save the reminder.')
    } finally {
      setBusy(false)
    }
  }

  async function cancel(id: string) {
    setError(null)
    try {
      await ep.cancelReminder(id)
      await load()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Could not cancel the reminder.')
    }
  }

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
      <Card title="New reminder">
        <Field label="Remind me to" value={text} maxLength={500} onChangeText={setText} placeholder="Call Mum" />
        <Text style={s.label}>When</Text>
        {Platform.OS === 'android' ? (
          <View style={{ marginBottom: 12 }}>
            <Button label={formatWhen(when.toISOString())} kind="ghost" onPress={pickAndroid} />
          </View>
        ) : (
          <DateTimePicker
            value={when}
            mode="datetime"
            display="compact"
            themeVariant="dark"
            minimumDate={new Date()}
            onValueChange={(_e, d) => setWhen(d)}
            style={{ alignSelf: 'flex-start', marginBottom: 12 }}
          />
        )}
        <View style={[s.row, { flexWrap: 'wrap', marginBottom: 12 }]}>
          {REPEAT.map(([value, label]) => {
            const on = repeat === value
            return (
              <Pressable
                key={label}
                accessibilityRole="radio"
                accessibilityState={{ selected: on }}
                onPress={() => setRepeat(value)}
                style={[s.pill, { paddingHorizontal: 10, paddingVertical: 6, borderColor: on ? C.cyan : C.line }]}
              >
                <Text style={{ color: on ? C.cyan : C.mist, fontSize: 13 }}>{label}</Text>
              </Pressable>
            )
          })}
        </View>
        <Button label="Add" busy={busy} disabled={!text.trim()} onPress={() => void add()} />
        <View style={{ marginTop: 8 }}>
          <Muted>Times are in your time zone ({localZone()}).</Muted>
        </View>
      </Card>

      <Text style={[s.h1, { fontSize: 18 }]}>Upcoming</Text>
      {items.length === 0 ? <Muted>Nothing scheduled.</Muted> : null}
      {items.map((r) => (
        <Card key={r.id} style={[s.row, { justifyContent: 'space-between' }]}>
          <View style={{ flex: 1 }}>
            <Text style={s.text}>{r.text}</Text>
            <Muted>
              {formatWhen(r.due_at)}
              {r.repeat ? ` · ${REPEAT.find(([v]) => v === r.repeat)?.[1]}` : ''}
              {r.source === 'task' ? ' · set by a task' : ''}
              {r.status === 'missed' ? ' · missed while MIRA was offline' : ''}
            </Muted>
          </View>
          {r.status === 'scheduled' ? (
            <Pressable
              accessibilityRole="button"
              accessibilityLabel={`Cancel ${r.text}`}
              hitSlop={10}
              onPress={() => void cancel(r.id)}
            >
              <Text style={{ color: C.mist }}>Cancel</Text>
            </Pressable>
          ) : null}
        </Card>
      ))}
    </ScrollView>
  )
}
