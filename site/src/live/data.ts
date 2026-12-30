// What the live page knows: the plan, which is built into it, and now.json, the one file that it asks for. tests/live/now.py makes that file.
// A file that says something else than that program can say, or two things that do not go together, is refused as a whole.
import plan from '../../live-plan.json' with { type: 'json' }
import { results } from './words.ts'

export const newsURL = 'https://raw.githubusercontent.com/StephenSook/as-you-were-live/main/now.json'
export const slots = plan.slots.map((slot) => Date.parse(slot))
export const end = Date.parse(plan.ends_utc)

export type Round = { result: (typeof results)[number]; silence: number | null; open: number | null; total: number; missing: number | null; console: string[]; files: string }
export type News = { at: number; state: 'live' | 'paused' | 'ended'; stopped: string | null; lost: number; playing: number | null; judging: number | null; rounds: Map<number, Round> }

function need(good: unknown): asserts good {
  if (!good) throw new Error('now.json is not what the page can read')
}

function fields<Name extends string>(value: unknown, names: readonly Name[]): Record<Name, unknown> {
  need(typeof value === 'object' && value !== null && !Array.isArray(value))
  need(Object.keys(value).length === names.length && names.every((name) => Object.hasOwn(value, name)))
  return value as Record<Name, unknown>
}

function utc(value: unknown): number {
  need(typeof value === 'string' && /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/.test(value))
  const ms = Date.parse(value)
  // The 30th of February is none.
  need(Number.isFinite(ms) && new Date(ms).toISOString() === value.replace('Z', '.000Z'))
  return ms
}

function count(value: unknown, most = Number.MAX_SAFE_INTEGER): number {
  need(typeof value === 'number' && Number.isSafeInteger(value) && value >= 0 && value <= most)
  return value
}

const orNull = <T>(value: unknown, read: (value: unknown) => T): T | null => (value === null ? null : read(value))

function round(value: unknown, number: number): Round {
  const one = fields(value, ['slot_utc', 'result', 'longest_silence_ms', 'connections_open', 'connections_total', 'confirmed_missing', 'console', 'files'])
  const result = results.find((word) => word === one.result)
  const lines = one.console
  need(result && Array.isArray(lines) && lines.every((line) => typeof line === 'string') && one.files === `results/live-1/round-${number}`)
  const total = count(one.connections_total)
  const [silence, open, missing] = [orNull(one.longest_silence_ms, count), orNull(one.connections_open, (n) => count(n, total)), orNull(one.confirmed_missing, count)]
  need(result !== 'HELD' || (silence !== null && open === total && missing === 0))
  // What the plan calls a loss is told as one.
  need(result === 'LOST' || ((open === null || open === total) && !missing))
  need(result !== 'NOT BEGUN' || (silence === null && open === null && missing === null && lines.length === 0))
  return { result, silence, open, total, missing, console: lines, files: one.files }
}

export function readNews(value: unknown): News {
  const its = fields(value, ['schema', 'at_utc', 'state', 'stopped', 'lost', 'playing', 'judging', 'rounds'])
  const { state, stopped } = its
  need(its.schema === 1 && (state === 'live' || state === 'paused' || state === 'ended') && Array.isArray(its.rounds))
  need(stopped === null || (typeof stopped === 'string' && stopped.trim() && state === 'ended'))
  const at = utc(its.at_utc)
  const rounds = new Map<number, Round>()
  let last = -1
  // Each one is a slot of the plan whose time has come, and they stand in its order. So none stands there twice.
  const place = (slot: number) => {
    const n = slots.indexOf(slot)
    need(n > last && slot <= at)
    return (last = n)
  }
  for (const one of its.rounds) {
    const slot = utc((one as { slot_utc?: unknown } | null)?.slot_utc)
    rounds.set(slot, round(one, place(slot) + 1))
  }
  // The round without a word comes after all that have one. It is played now, or, once all has ended, only judged.
  const [playing, judging] = [orNull(its.playing, utc), orNull(its.judging, utc)]
  need((state === 'ended' ? playing : judging) === null)
  for (const slot of [playing, judging]) if (slot !== null) place(slot)
  const lost = count(its.lost)
  need(lost === [...rounds.values()].filter(({ result }) => result === 'LOST').length)
  return { at, state, stopped, lost, playing, judging, rounds }
}
