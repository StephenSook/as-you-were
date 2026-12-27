// The part of a round that is drawn, a rule from before any data: from 2 s before the first panic to 5 s after it. When the
// recording begins later than that, the drawing begins with it. When the comeback takes longer than 4 s, it ends 1 s after it.
import type { Control, Run } from './run.ts'

const BEFORE_MS = 2000
const AFTER_MS = 5000
const BACK_MS = 1000

export type Window = { from: number; to: number; rows: { t: number; count: number; line: number }[]; low: number; high: number }

export const panicOf = (run: Run | Control): number => run.events.find((e) => e.step === 'panic')!.t_ms

// What stands beside a run has the window of that run, laid around its own panic.
export function windowOf(run: Run | Control, beside: Run | Control = run): Window {
  const panic = panicOf(run)
  const before = Math.min(BEFORE_MS, panicOf(beside) - beside.samples[0]![0])
  const after = Math.max(AFTER_MS, 'silences' in beside ? beside.silences[0]![1] + BACK_MS - panicOf(beside) : 0)
  const [from, to] = [panic - before, panic + after]
  const rows = run.samples
    .map(([t, count], i) => ({ t, count, line: run.sample_lines[i]! }))
    .filter((row) => row.t >= from && row.t <= to)
  const counts = rows.map((row) => row.count)
  return { from, to, rows, low: Math.min(...counts), high: Math.max(...counts) }
}
