import { useEffect, useState } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { Orb } from './components/Orb'
import { Shell } from './components/Shell'
import { api } from './lib/api'
import { AuthProvider, useAuth } from './lib/auth'
import { Realtime, type LinkState } from './lib/realtime'
import { AuthPage } from './pages/AuthPage'
import { Devices } from './pages/Devices'
import { Home } from './pages/Home'
import { Security } from './pages/Security'

function Routed() {
  const { user, loading } = useAuth()
  const [link, setLink] = useState<LinkState>('connecting')

  useEffect(() => {
    if (!user) return
    const rt = new Realtime(api, { onState: setLink })
    rt.start()
    return () => rt.stop()
  }, [user])

  if (loading) {
    return (
      <div className="grid min-h-full place-items-center">
        <Orb state="processing" size={140} />
      </div>
    )
  }
  if (!user) return <AuthPage />
  return (
    <Routes>
      <Route element={<Shell link={link} />}>
        <Route index element={<Home link={link} />} />
        <Route path="devices" element={<Devices />} />
        <Route path="security" element={<Security />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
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
