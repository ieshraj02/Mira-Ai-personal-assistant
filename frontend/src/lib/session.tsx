/** App-wide signed-in context: realtime link, settings and capabilities, kept in sync. */
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import { api } from './api'
import { endpoints, type Capability, type Settings } from './endpoints'
import { Realtime, type LinkState } from './realtime'

interface SessionState {
  link: LinkState
  rt: Realtime
  settings: Settings | null
  capabilities: Capability[]
  reloadSettings: () => Promise<void>
  reloadCapabilities: () => Promise<void>
  saveSettings: (patch: Partial<Settings>) => Promise<Settings>
  can: (id: string) => boolean
  /** Task steps waiting for the user's yes or no, across all tasks. */
  pendingApprovals: number
}

const Ctx = createContext<SessionState | null>(null)

export function SessionProvider({ children }: { children: ReactNode }) {
  const [link, setLink] = useState<LinkState>('connecting')
  const rt = useMemo(() => new Realtime(api, { onState: setLink }), [])
  const [settings, setSettings] = useState<Settings | null>(null)
  const [capabilities, setCaps] = useState<Capability[]>([])
  const [pendingApprovals, setPending] = useState(0)

  const reloadSettings = useCallback(async () => setSettings(await endpoints.settings()), [])
  const reloadCapabilities = useCallback(async () => setCaps(await endpoints.capabilities()), [])
  const saveSettings = useCallback(async (patch: Partial<Settings>) => {
    const s = await endpoints.patchSettings(patch)
    setSettings(s)
    return s
  }, [])

  useEffect(() => {
    const load = () =>
      endpoints
        .approvals()
        .then((a) => setPending(a.length))
        .catch(() => {})
    void load()
    return rt.subscribe((ev) => {
      if (ev.type === 'sync' && ev.entity === 'task') void load()
    })
  }, [rt])

  useEffect(() => {
    rt.start()
    void reloadSettings().catch(() => {})
    void reloadCapabilities().catch(() => {})
    const off = rt.subscribe((ev) => {
      if (ev.type === 'sync' && ev.entity === 'settings') void reloadSettings().catch(() => {})
      if (ev.type === 'sync' && ev.entity === 'keys') void reloadCapabilities().catch(() => {})
    })
    return () => {
      off()
      rt.stop()
    }
  }, [rt, reloadSettings, reloadCapabilities])

  // While free local models are still downloading on the server's first run, check back so
  // features switch on by themselves.
  const warming = capabilities.some(
    (c) =>
      !c.available &&
      ['chat', 'local_brain', 'local_speech', 'local_listening', 'wake_word'].includes(c.id),
  )
  useEffect(() => {
    if (!warming) return
    const id = setInterval(() => void reloadCapabilities().catch(() => {}), 20_000)
    return () => clearInterval(id)
  }, [warming, reloadCapabilities])

  const can = useCallback(
    (id: string) => capabilities.find((c) => c.id === id)?.available ?? false,
    [capabilities],
  )

  return (
    <Ctx.Provider
      value={{
        link,
        rt,
        settings,
        capabilities,
        reloadSettings,
        reloadCapabilities,
        saveSettings,
        can,
        pendingApprovals,
      }}
    >
      {children}
    </Ctx.Provider>
  )
}

export function useSession(): SessionState {
  const v = useContext(Ctx)
  if (!v) throw new Error('useSession outside SessionProvider')
  return v
}
