/**
 * Keeps on-device reminder notifications in step with the server, and shows a banner when a
 * reminder fires while the app is open. Dismissing here dismisses it on every device.
 */
import { useCallback, useEffect, useState } from 'react'
import { Pressable, Text, View } from 'react-native'
import { useSafeAreaInsets } from 'react-native-safe-area-context'
import { setupNotifications, syncReminderNotifications } from '../lib/notify'
import { useConn, useSession } from '../lib/session'
import { C, s } from './ui'

interface Banner {
  id: string
  text: string
}

export function ReminderBridge() {
  const { ep, rt } = useConn()
  const { link } = useSession()
  const insets = useSafeAreaInsets()
  const [banners, setBanners] = useState<Banner[]>([])

  const resync = useCallback(async () => {
    const [list, alerts] = await Promise.all([ep.reminders(), ep.reminderAlerts()])
    setBanners(alerts.map((a) => ({ id: a.id, text: a.text })))
    if (await setupNotifications()) await syncReminderNotifications(list)
  }, [ep])

  useEffect(() => {
    if (link === 'online') void resync().catch(() => {})
  }, [link, resync])

  useEffect(
    () =>
      rt.subscribe((ev) => {
        if (ev.type === 'sync' && ev.entity === 'reminders') void resync().catch(() => {})
        if (ev.type === 'reminder')
          setBanners((b) => [{ id: String(ev.id), text: String(ev.text) }, ...b.filter((x) => x.id !== ev.id)])
        if (ev.type === 'reminder.ack') setBanners((b) => b.filter((x) => x.id !== ev.id))
      }),
    [rt, resync],
  )

  if (banners.length === 0) return null
  return (
    <View
      pointerEvents="box-none"
      style={{ position: 'absolute', top: insets.top + 8, left: 12, right: 12, gap: 8 }}
    >
      {banners.slice(0, 3).map((b) => (
        <View
          key={b.id}
          accessibilityRole="alert"
          style={[s.card, s.row, { borderColor: C.amber, justifyContent: 'space-between' }]}
        >
          <Text style={[s.text, { flex: 1 }]}>{b.text}</Text>
          <Pressable
            accessibilityRole="button"
            accessibilityLabel={`Dismiss ${b.text}`}
            hitSlop={12}
            onPress={() => {
              setBanners((x) => x.filter((y) => y.id !== b.id))
              void ep.ackReminder(b.id).catch(() => {})
            }}
          >
            <Text style={{ color: C.mist }}>Dismiss</Text>
          </Pressable>
        </View>
      ))}
    </View>
  )
}
