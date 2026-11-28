/**
 * Reminders as on-device notifications: they fire at the right time even if the app is closed
 * or the phone is offline. No push server or paid service involved.
 */
import * as Notifications from 'expo-notifications'
import { Platform } from 'react-native'
import { planNotifications } from './plan'
import type { Reminder } from './types'

const CHANNEL = 'reminders'
const TAG = 'mira-reminder'

let configured = false

export async function setupNotifications(): Promise<boolean> {
  if (!configured) {
    Notifications.setNotificationHandler({
      handleNotification: async () => ({
        shouldShowBanner: true,
        shouldShowList: true,
        shouldPlaySound: true,
        shouldSetBadge: false,
      }),
    })
    if (Platform.OS === 'android') {
      // Android 13+ only shows the permission prompt once a channel exists.
      await Notifications.setNotificationChannelAsync(CHANNEL, {
        name: 'Reminders',
        importance: Notifications.AndroidImportance.HIGH,
      })
    }
    configured = true
  }
  const current = await Notifications.getPermissionsAsync()
  if (current.granted) return true
  if (!current.canAskAgain) return false
  return (await Notifications.requestPermissionsAsync()).granted
}

/** Replace MIRA's scheduled notifications with the current upcoming reminders. */
export async function syncReminderNotifications(reminders: Reminder[]): Promise<number> {
  const scheduled = await Notifications.getAllScheduledNotificationsAsync()
  await Promise.all(
    scheduled
      .filter((n) => n.content.data?.tag === TAG)
      .map((n) => Notifications.cancelScheduledNotificationAsync(n.identifier)),
  )
  const plan = planNotifications(reminders)
  for (const p of plan) {
    await Notifications.scheduleNotificationAsync({
      identifier: `mira-${p.id}`,
      content: { title: 'Reminder', body: p.text, data: { tag: TAG, reminderId: p.id } },
      trigger: {
        type: Notifications.SchedulableTriggerInputTypes.DATE,
        date: p.date,
        channelId: CHANNEL,
      },
    })
  }
  return plan.length
}
