import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { Orb } from './components/Orb'
import { ReminderAlerts } from './components/ReminderAlerts'
import { Shell } from './components/Shell'
import { WakeWord } from './components/WakeWord'
import { HandsFreeListener } from './components/HandsFree'
import { AuthProvider, useAuth } from './lib/auth'
import { SessionProvider, useSession } from './lib/session'
import { VoiceProvider } from './lib/voice/VoiceProvider'
import { AuthPage } from './pages/AuthPage'
import { Conversations } from './pages/Conversations'
import { Devices } from './pages/Devices'
import { Home } from './pages/Home'
import { MemoryPage } from './pages/MemoryPage'
import { ModelManager } from './pages/ModelManager'
import { Security } from './pages/Security'
import { RemindersPage } from './pages/RemindersPage'
import { ServicesPage } from './pages/ServicesPage'
import { SettingsPage } from './pages/SettingsPage'
import { TasksPage } from './pages/TasksPage'

function SignedIn() {
  const { link, settings, pendingApprovals } = useSession()
  return (
    <VoiceProvider>
      <WakeWord />
      <HandsFreeListener />
      <ReminderAlerts />
      <Routes>
        <Route element={<Shell
            link={link}
            name={settings?.assistant_name}
            badges={{ '/tasks': pendingApprovals }}
          />}>
          <Route index element={<Home />} />
          <Route path="conversations" element={<Conversations />} />
          <Route path="conversations/:id" element={<Conversations />} />
          <Route path="memory" element={<MemoryPage />} />
          <Route path="tasks" element={<TasksPage />} />
          <Route path="tasks/:id" element={<TasksPage />} />
          <Route path="reminders" element={<RemindersPage />} />
          <Route path="services" element={<ServicesPage />} />
          <Route path="models" element={<ModelManager />} />
          <Route path="settings" element={<SettingsPage />} />
          <Route path="devices" element={<Devices />} />
          <Route path="security" element={<Security />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </VoiceProvider>
  )
}

function Routed() {
  const { user, loading } = useAuth()
  if (loading) {
    return (
      <div className="grid min-h-full place-items-center">
        <Orb state="processing" size={140} />
      </div>
    )
  }
  if (!user) return <AuthPage />
  return (
    <SessionProvider>
      <SignedIn />
    </SessionProvider>
  )
}

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <Routed />
      </AuthProvider>
    </BrowserRouter>
  )
}
