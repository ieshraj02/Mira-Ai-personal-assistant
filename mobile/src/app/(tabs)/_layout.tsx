import Ionicons from '@expo/vector-icons/Ionicons'
import { Tabs } from 'expo-router'
import type { ComponentProps } from 'react'
import type { ColorValue } from 'react-native'
import { C } from '../../components/ui'
import { useSession } from '../../lib/session'

type Icon = ComponentProps<typeof Ionicons>['name']
const icon =
  (name: Icon) =>
  ({ color, size }: { color: ColorValue; size: number }) => (
    <Ionicons name={name} color={typeof color === 'string' ? color : C.mist} size={size} />
  )

export default function TabLayout() {
  const { pendingApprovals, settings } = useSession()
  return (
    <Tabs
      screenOptions={{
        headerStyle: { backgroundColor: C.void },
        headerTintColor: C.frost,
        headerShadowVisible: false,
        tabBarStyle: { backgroundColor: C.panel, borderTopColor: C.line },
        tabBarActiveTintColor: C.cyan,
        tabBarInactiveTintColor: C.mist,
        sceneStyle: { backgroundColor: C.void },
      }}
    >
      <Tabs.Screen
        name="index"
        options={{ title: settings?.assistant_name ?? 'MIRA', tabBarLabel: 'Talk', tabBarIcon: icon('mic') }}
      />
      <Tabs.Screen name="chat" options={{ title: 'Chat', tabBarIcon: icon('chatbubbles') }} />
      <Tabs.Screen
        name="tasks"
        options={{
          title: 'Tasks',
          tabBarIcon: icon('checkmark-done'),
          tabBarBadge: pendingApprovals > 0 ? pendingApprovals : undefined,
        }}
      />
      <Tabs.Screen name="reminders" options={{ title: 'Reminders', tabBarIcon: icon('alarm') }} />
      <Tabs.Screen name="settings" options={{ title: 'Settings', tabBarIcon: icon('settings') }} />
    </Tabs>
  )
}
