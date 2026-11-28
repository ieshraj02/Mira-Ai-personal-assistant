/**
 * MIRA's central presence. Visual state is driven by the assistant state machine; `level`
 * (0..1) will be fed by the live microphone / playback analyser in Phase 4.
 */
import { PALETTE, STATE_LABEL, type AssistantState } from '../lib/assistantState'

export function Orb({
  state,
  level = 0,
  size = 280,
}: {
  state: AssistantState
  level?: number
  size?: number
}) {
  const [hi, mid, lo] = PALETTE[state]
  const scale = 1 + Math.min(1, Math.max(0, level)) * 0.12
  const spin = state === 'processing' || state === 'executing' ? '6s' : '24s'
  return (
    <div
      role="img"
      aria-label={`MIRA is ${STATE_LABEL[state].toLowerCase()}`}
      data-state={state}
      className="relative grid place-items-center"
      style={{ width: size, height: size }}
    >
      {(state === 'listening' || state === 'speaking') && (
        <>
          {[0, 1].map((i) => (
            <span
              key={i}
              className="absolute inset-0 rounded-full border"
              style={{
                borderColor: mid,
                animation: `orb-pulse 2.4s ease-out ${i * 1.2}s infinite`,
              }}
            />
          ))}
        </>
      )}
      <div
        className="absolute inset-[6%] rounded-full blur-2xl opacity-60 transition-colors duration-700"
        style={{ background: `radial-gradient(circle, ${mid} 0%, ${lo} 55%, transparent 75%)` }}
      />
      <div
        className="absolute inset-[14%] rounded-full transition-transform duration-150"
        style={{ transform: `scale(${scale})`, animation: 'orb-breathe 6s ease-in-out infinite' }}
      >
        <div
          className="h-full w-full rounded-full transition-[background] duration-700"
          style={{
            background: `conic-gradient(from 0deg, ${lo}, ${mid}, ${hi}, ${mid}, ${lo})`,
            animation: `orb-spin ${spin} linear infinite`,
            filter: 'blur(1px) saturate(1.2)',
            boxShadow: `0 0 80px ${mid}55, inset 0 0 60px #00000080`,
          }}
        />
        <div
          className="absolute inset-[18%] rounded-full"
          style={{
            background: `radial-gradient(circle at 38% 32%, ${hi}ee 0%, ${mid}66 35%, #050816 78%)`,
          }}
        />
      </div>
    </div>
  )
}
