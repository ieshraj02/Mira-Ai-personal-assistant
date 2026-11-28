/**
 * Signed-in state for the phone: which server, the API client, the realtime link, settings and
 * capabilities. Everything here mirrors the web app's session, so both stay in sync live.
 */
import * as SecureStore from 'expo-secure-store'
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import { Platform } from 'react-native'
import * as Device from 'expo-device'
import { apiBase, MiraApi, normaliseServer, secureTokenStore } from './api'
import { endpointsFor, type Endpoints } from './endpoints'
import { Realtime, type LinkState } from './realtime'
import type { Capability, Settings } from './types'

const SERVER_KEY = 'mira.server'

interface Connected {
  server: string
  api: MiraApi
  rt: Realtime
  ep: Endpoints
}

interface SessionState {
  ready: boolean
  server: string | null
  signedIn: boolean
  link: LinkState
  conn: Connected | null
  settings: Settings | null
  capabilities: Capability[]
  pendingApprovals: number
  can: (id: string) => boolean
  signIn: (server: string, identifier: string, password: string) => Promise<void>
  signOut: () => Promise<void>
  reload: () => Promise<void>
}

const Ctx = createContext<SessionState | null>(null)

function connect(server: string, onState: (s: LinkState) => void): Connected {
  const base = apiBase(server)
  const api = new MiraApi(secureTokenStore(server), base)
  return { server, api, ep: endpointsFor(api), rt: new Realtime(api, base, { onState }) }
}

export function deviceInfo() {
  const name = Device.deviceName || Device.modelName || (Platform.OS === 'ios' ? 'iPhone' : 'Phone')
  return {
    device_name: `${name} (MIRA app)`.slice(0, 100),
    platform: (Platform.OS === 'ios' ? 'ios' : 'android') as 'ios' | 'android',
  }
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const [ready, setReady] = useState(false)
  const [conn, setConn] = useState<Connected | null>(null)
  const [signedIn, setSignedIn] = useState(false)
  const [link, setLink] = useState<LinkState>('offline')
  const [settings, setSettings] = useState<Settings | null>(null)
  const [capabilities, setCaps] = useState<Capability[]>([])
  const [pendingApprovals, setPending] = useState(0)

  // Restore the last server and session on launch.
  useEffect(() => {
    let server: string | null = null
    try {
      server = SecureStore.getItem(SERVER_KEY)
    } catch {
      server = null
    }
    if (server) {
      const c = connect(server, setLink)
      setConn(c)
      setSignedIn(c.api.hasStoredSession())
    }
    setReady(true)
  }, [])

  const reload = useCallback(async () => {
    if (!conn) return
    const [s, caps, approvals] = await Promise.all([
      conn.ep.settings(),
      conn.ep.capabilities(),
      conn.ep.approvals(),
    ])
    setSettings(s)
    setCaps(caps)
    setPending(approvals.length)
  }, [conn])

  // Realtime link and live sync while signed in.
  useEffect(() => {
    if (!conn || !signedIn) return
    conn.api.onSessionChange = (on) => setSignedIn(on)
    const rt = conn.rt
    rt.start()
    void reload().catch(() => {})
    const off = rt.subscribe((ev) => {
      if (ev.type !== 'sync') return
      if (ev.entity === 'settings') void conn.ep.settings().then(setSettings).catch(() => {})
      if (ev.entity === 'keys' || ev.entity === 'integrations')
        void conn.ep.capabilities().then(setCaps).catch(() => {})
      if (ev.entity === 'task')
        void conn.ep
          .approvals()
          .then((a) => setPending(a.length))
          .catch(() => {})
    })
    return () => {
      off()
      rt.stop()
    }
  }, [conn, signedIn, reload])

  const signIn = useCallback(async (raw: string, identifier: string, password: string) => {
    const server = normaliseServer(raw)
    const c = connect(server, setLink)
    await c.api.login(identifier, password, deviceInfo())
    SecureStore.setItem(SERVER_KEY, server)
    setConn(c)
    setSignedIn(true)
  }, [])

  const signOut = useCallback(async () => {
    await conn?.api.logout()
    setSignedIn(false)
    setSettings(null)
    setCaps([])
    setPending(0)
  }, [conn])

  const can = useCallback(
    (id: string) => capabilities.find((c) => c.id === id)?.available ?? false,
    [capabilities],
  )

  const value = useMemo<SessionState>(
    () => ({
      ready,
      server: conn?.server ?? null,
      signedIn,
      link,
      conn,
      settings,
      capabilities,
      pendingApprovals,
      can,
      signIn,
      signOut,
      reload,
    }),
    [ready, conn, signedIn, link, settings, capabilities, pendingApprovals, can, signIn, signOut, reload],
  )
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export function useSession(): SessionState {
  const v = useContext(Ctx)
  if (!v) throw new Error('useSession outside SessionProvider')
  return v
}

/** For screens that only render when signed in. */
export function useConn(): Connected {
  const { conn } = useSession()
  if (!conn) throw new Error('not connected')
  return conn
}
