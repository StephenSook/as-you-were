// Plays a recorded run again in real time: every event and every count at the moment the caller saw it.
import type { Run, RunEvent } from '../data/run.ts'

export type More = {
  // The window of the run to play, in the run's milliseconds. Without it: the whole run.
  from?: number
  to?: number
  count?: (count: number) => void
  done?: () => void
}

export function replay(run: Run, on: (e: RunEvent) => void, more: More = {}): { stop(): void } {
  const from = more.from ?? 0
  const to = more.to ?? Math.max(run.events.at(-1)?.t_ms ?? 0, run.samples.at(-1)?.[0] ?? 0)
  const events = run.events.filter((e) => e.t_ms >= from && e.t_ms <= to)
  const samples = run.samples.filter(([t]) => t >= from && t <= to)
  const zero = performance.now()
  let nextEvent = 0
  let nextSample = 0
  let frame = 0

  const tick = (): void => {
    const now = from + (performance.now() - zero)
    while (nextEvent < events.length && events[nextEvent]!.t_ms <= now) on(events[nextEvent++]!)
    // Only the newest count is shown. A frame that comes late skips the ones it missed.
    let count: number | undefined
    while (nextSample < samples.length && samples[nextSample]![0] <= now) count = samples[nextSample++]![1]
    if (count !== undefined) more.count?.(count)
    if (now >= to) {
      more.done?.()
      return
    }
    frame = requestAnimationFrame(tick)
  }
  frame = requestAnimationFrame(tick)

  return { stop: () => cancelAnimationFrame(frame) }
}
