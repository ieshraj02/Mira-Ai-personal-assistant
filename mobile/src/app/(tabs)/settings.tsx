/**
 * Phone settings: which server you're on, the assistant's name and model choice, reminder
 * notifications, and what's available. API keys, voices and the rest live in the web app.
 */
import { useEffect, useState } from 'react'
import { Linking, Pressable, ScrollView, Text, View } from 'react-native'
import { Button, C, Card, ErrorText, Field, Muted, Pill, s } from '../../components/ui'
import { ApiError } from '../../lib/api'
import { setupNotifications } from '../../lib/notify'
import { useConn, useSession } from '../../lib/session'
import type { RoutingMode } from '../../lib/types'

const LINK = { online: ['Online', C.ok], connecting: ['Connecting', C.amber], offline: ['Offline', C.danger] } as const

const ROUTING: [RoutingMode, string][] = [
  ['auto', 'Automatic'],
  ['claude', 'Claude'],
  ['gemini', 'Gemini'],
]

export default function SettingsScreen() {
  const { ep, server } = useConn()
  const { link, settings, capabilities, reload, signOut } = useSession()
  const [name, setName] = useState(settings?.assistant_name ?? '')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notify, setNotify] = useState<boolean | null>(null)

  useEffect(() => {
    if (settings) setName(settings.assistant_name)
  }, [settings])

  async function save(patch: Parameters<typeof ep.patchSettings>[0]) {
    setBusy(true)
    setError(null)
    try {
      await ep.patchSettings(patch)
      await reload()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Could not save.')
    } finally {
      setBusy(false)
    }
  }

  const [linkLabel, linkColor] = LINK[link]

  return (
    <ScrollView style={s.screen} contentContainerStyle={s.content} keyboardShouldPersistTaps="handled">
      <ErrorText>{error}</ErrorText>
      <Card title="Server">
        <View style={[s.row, { justifyContent: 'space-between' }]}>
          <Text style={[s.text, { flex: 1 }]} numberOfLines={1}>
            {server}
          </Text>
          <Pill text={linkLabel} color={linkColor} />
        </View>
        <View style={{ marginTop: 12 }}>
          <Button label="Open the web app" kind="ghost" onPress={() => void Linking.openURL(server)} />
        </View>
        <View style={{ marginTop: 8 }}>
          <Muted>API keys, voices, memory and connected services are set up in the web app.</Muted>
        </View>
      </Card>

      <Card title="Assistant">
        <Field label="Name" value={name} maxLength={40} onChangeText={setName} autoCorrect={false} />
        <Button
          label="Save name"
          busy={busy}
          disabled={!name.trim() || name.trim() === settings?.assistant_name}
          onPress={() => void save({ assistant_name: name.trim() })}
        />
        <Text style={[s.label, { marginTop: 14 }]}>Which model answers</Text>
        <View style={[s.row, { flexWrap: 'wrap' }]}>
          {ROUTING.map(([value, label]) => {
            const on = settings?.routing_mode === value
            return (
              <Pressable
                key={value}
                accessibilityRole="radio"
                accessibilityState={{ selected: on }}
                disabled={busy}
                onPress={() => void save({ routing_mode: value })}
                style={[s.pill, { paddingHorizontal: 10, paddingVertical: 6, borderColor: on ? C.cyan : C.line }]}
              >
                <Text style={{ color: on ? C.cyan : C.mist, fontSize: 13 }}>{label}</Text>
              </Pressable>
            )
          })}
        </View>
      </Card>

      <Card title="Reminder notifications">
        <Muted>
          Reminders are scheduled on this phone, so they still go off when the app is closed or offline.
        </Muted>
        <View style={{ marginTop: 10 }}>
          {notify === false ? (
            <Muted>Notifications are off for MIRA. Turn them on in your phone's settings.</Muted>
          ) : (
            <Button
              label={notify ? 'Notifications are on' : 'Allow notifications'}
              kind="ghost"
              disabled={notify === true}
              onPress={() => void setupNotifications().then(setNotify)}
            />
          )}
        </View>
      </Card>

      <Card title="What's available">
        {capabilities.map((c) => (
          <View key={c.id} style={{ marginBottom: 8 }}>
            <View style={s.row}>
              <Text style={{ color: c.available ? C.ok : C.mist }}>{c.available ? '●' : '○'}</Text>
              <Text style={s.text}>{c.label}</Text>
            </View>
            {!c.available && c.reason ? <Muted>{c.reason}</Muted> : null}
          </View>
        ))}
      </Card>

      <Button label="Sign out" kind="danger" onPress={() => void signOut()} />
    </ScrollView>
  )
}
