import { Stack } from 'expo-router'
import { StatusBar } from 'expo-status-bar'
import { ActivityIndicator, View } from 'react-native'
import { SafeAreaProvider } from 'react-native-safe-area-context'
import { ReminderBridge } from '../components/ReminderBridge'
import { SignIn } from '../components/SignIn'
import { C } from '../components/ui'
import { SessionProvider, useSession } from '../lib/session'

function Gate() {
  const { ready, signedIn } = useSession()
  if (!ready)
    return (
      <View style={{ flex: 1, backgroundColor: C.void, justifyContent: 'center' }}>
        <ActivityIndicator color={C.cyan} />
      </View>
    )
  if (!signedIn) return <SignIn />
  return (
    <View style={{ flex: 1, backgroundColor: C.void }}>
      <Stack screenOptions={{ contentStyle: { backgroundColor: C.void } }}>
        <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
      </Stack>
      <ReminderBridge />
    </View>
  )
}

export default function RootLayout() {
  return (
    <SafeAreaProvider>
      <SessionProvider>
        <StatusBar style="light" />
        <Gate />
      </SessionProvider>
    </SafeAreaProvider>
  )
}
