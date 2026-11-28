import { NavLink, Outlet } from 'react-router-dom'
import { useAuth } from '../lib/auth'
import { NAV } from '../lib/nav'
import type { LinkState } from '../lib/realtime'

const LINK_STYLE: Record<LinkState, string> = {
  online: 'bg-ok',
  connecting: 'bg-amber-400 animate-pulse',
  offline: 'bg-danger',
}

export function Shell({
  link,
  name = 'MIRA',
  badges = {},
}: {
  link: LinkState
  name?: string
  /** Small counts next to nav items, keyed by route (e.g. pending approvals on /tasks). */
  badges?: Record<string, number>
}) {
  const { user, logout } = useAuth()
  return (
    <div className="flex min-h-full flex-col md:flex-row">
      <aside className="glass flex shrink-0 flex-col gap-1 border-0 border-b p-4 md:w-64 md:border-r md:border-b-0">
        <div className="mb-4 flex items-center justify-between md:mb-8">
          <span className="font-display text-xl font-semibold tracking-[0.3em] text-frost">
            {name.toUpperCase()}
          </span>
          <span
            className="flex items-center gap-2 text-xs text-mist"
            title={`Realtime link: ${link}`}
          >
            <span className={`h-2 w-2 rounded-full ${LINK_STYLE[link]}`} />
            {link}
          </span>
        </div>
        <nav aria-label="Main" className="flex gap-1 overflow-x-auto md:flex-col">
          {NAV.map((item) =>
            item.to ? (
              <NavLink
                key={item.label}
                to={item.to}
                end={item.to === '/'}
                className={({ isActive }) =>
                  `whitespace-nowrap rounded-lg px-3 py-2 text-sm transition-colors ${
                    isActive
                      ? 'bg-cyan/10 text-cyan shadow-[inset_2px_0_0_var(--color-cyan)]'
                      : 'text-frost/80 hover:bg-white/5'
                  }`
                }
              >
                <span className="flex items-center justify-between gap-2">
                  {item.label}
                  {(badges[item.to] ?? 0) > 0 && (
                    <span
                      className="rounded-full bg-amber-400/20 px-1.5 text-[10px] text-amber-300"
                      aria-label={`${badges[item.to]} waiting for you`}
                    >
                      {badges[item.to]}
                    </span>
                  )}
                </span>
              </NavLink>
            ) : (
              <span
                key={item.label}
                aria-disabled="true"
                className="flex items-center justify-between gap-2 whitespace-nowrap rounded-lg px-3 py-2 text-sm text-mist/50"
              >
                {item.label}
                <span className="rounded border border-line px-1.5 text-[10px] uppercase tracking-wider">
                  Phase {item.phase}
                </span>
              </span>
            ),
          )}
        </nav>
        <div className="mt-auto hidden border-t border-line pt-4 text-sm md:block">
          <div className="truncate text-frost">{user?.username}</div>
          <button
            type="button"
            onClick={() => void logout()}
            className="mt-1 text-mist hover:text-cyan"
          >
            Sign out
          </button>
        </div>
      </aside>
      <main className="flex-1 p-4 md:p-10">
        <Outlet />
      </main>
    </div>
  )
}
