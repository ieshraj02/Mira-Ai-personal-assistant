import type { ReactNode } from 'react'

export function Card({
  title,
  description,
  children,
  aside,
}: {
  title: string
  description?: ReactNode
  children: ReactNode
  aside?: ReactNode
}) {
  return (
    <section className="glass rounded-2xl p-5">
      <div className="mb-4 flex items-start justify-between gap-4">
        <div>
          <h2 className="font-display text-lg font-light">{title}</h2>
          {description && <p className="mt-0.5 text-sm text-mist">{description}</p>}
        </div>
        {aside}
      </div>
      {children}
    </section>
  )
}

export const inputCls =
  'w-full rounded-lg border border-line bg-void/60 px-3 py-2 text-sm text-frost placeholder:text-mist/60 outline-none focus:border-cyan focus:ring-2 focus:ring-cyan/20'

export const buttonCls =
  'rounded-lg bg-gradient-to-r from-cyan to-violet px-4 py-2 text-sm font-medium text-void transition-opacity disabled:opacity-50'

export const ghostCls =
  'rounded-lg border border-line px-3 py-1.5 text-sm text-frost/90 hover:border-cyan hover:text-cyan disabled:opacity-50'

export function Slider({
  label,
  value,
  onChange,
  low,
  high,
}: {
  label: string
  value: number
  onChange: (v: number) => void
  low: string
  high: string
}) {
  return (
    <label className="block">
      <div className="flex justify-between text-sm">
        <span>{label}</span>
        <span className="text-mist">{value}</span>
      </div>
      <input
        type="range"
        min={0}
        max={10}
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
        className="w-full accent-cyan"
      />
      <div className="flex justify-between text-[11px] text-mist/70">
        <span>{low}</span>
        <span>{high}</span>
      </div>
    </label>
  )
}

export function Pill({ ok, children }: { ok: boolean | null; children: ReactNode }) {
  const cls =
    ok === null
      ? 'bg-white/5 text-mist'
      : ok
        ? 'bg-ok/15 text-ok'
        : 'bg-danger/15 text-danger'
  return <span className={`rounded px-1.5 py-0.5 text-[11px] uppercase ${cls}`}>{children}</span>
}

export function Saved({ at }: { at: number | null }) {
  if (!at) return null
  return <span className="text-xs text-ok">Saved</span>
}
