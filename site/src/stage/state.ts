// What the scene shows at one moment of the run. It depends on nothing but the run and the time, so the same moment
// always looks the same: when the button plays the run, when the scroll drives through it, and when the scroll goes back.
import type { Run, RunEvent, Step } from '../data/run.ts'
import tokens from '../../tokens/tokens.json' with { type: 'json' }

export type ServerNow = {
  state: 'running' | 'down' | 'second'
  full: boolean
  protected: boolean
  // The farthest step of this server since its crash, and the words of its panic.
  said: Step | 'start'
  panic: string
  // How far it has fallen: 0 stands, 1 lies on the ground.
  fall: number
  // True from the first moment that it lay on the ground.
  hit: boolean
  // How much of the second Linux is out of the ground.
  up: number
  // How much of the dead one has gone, and how much of the next second Linux is there.
  gone: number
  next: number
}

export type State = {
  count: number
  // Before the silence: null. At the first answer: one past the last part.
  recovery: number | null
  // How long the caller has heard nothing by now, in ms. Null outside that silence.
  silent: number | null
  // The light of the page: 1 fills it, 0 is only what the memory holds.
  light: number
  servers: ServerNow[]
}

const { motion } = tokens
const ms = (name: 'fall' | 'rise' | 'ground'): number => parseFloat(motion[name])

// A curve of the tokens, written as the style sheets write it: linear(0, 0.1 20%, 1).
function curve(text: string): (share: number) => number {
  const points = text.slice(text.indexOf('(') + 1, -1).split(',').map((point) => point.trim().split(/\s+/).map(parseFloat))
  const known = points.map(([value, at], i) => ({ value: value!, at: at === undefined ? (i === 0 ? 0 : 1) : at / 100 }))
  return (share) => {
    const i = known.findIndex((point) => point.at >= share)
    if (i <= 0) return known[i === 0 ? 0 : known.length - 1]!.value
    const [a, b] = [known[i - 1]!, known[i]!]
    return a.value + ((b.value - a.value) * (share - a.at)) / (b.at - a.at)
  }
}

const falls = curve(motion['ease-fall'])
const rises = curve(motion['ease-rise'])
const evenly = (share: number): number => share
const softly = (share: number): number => (share < 0.5 ? 4 * share ** 3 : 1 - (2 - 2 * share) ** 3 / 2)

// The share of the slab at which it meets the ground.
const HIT = motion['ease-fall'].split(',').map((point) => point.trim().split(/\s+/)).find(([value]) => value === '1')
const HIT_MS = (ms('fall') * parseFloat(HIT?.[1] ?? '100')) / 100

// How much of the second Linux is out of the ground: asleep, as the small system that woke, and as the whole server.
export const ASLEEP = 0.05
const SMALL = 0.66

type Move = { at: number; to: number; ms: number; ease: (share: number) => number; from?: number }

// The value of something that moves again and again. Each move starts where the one before had come to.
function value(moves: Move[], t: number, ahead: number, start: number): number {
  let now = start
  moves.forEach((move, i) => {
    const until = moves[i + 1]?.at ?? Infinity
    const gone = Math.min(until, i === moves.length - 1 ? t + ahead : t) - move.at
    const share = move.ms === 0 ? 1 : Math.min(1, gone / move.ms)
    const from = move.from ?? now
    now = share >= 1 ? move.to : from + (move.to - from) * move.ease(share)
  })
  return now
}

// How far a server has come: a new kernel is there when the second Linux is, and the rest is in the order of the steps.
const order: (Step | 'start')[] = ['start', 'panic', 'kernel_changed', 'second_linux', 'virtax_runs', 'machine_runs', 'full_server', 'protected']
const rank = (step: Step | 'start'): number => order.indexOf(step)

export function countAt(run: Run, t: number): number {
  // The samples are in order: the last one that is not later than t.
  let low = 0
  let high = run.samples.length - 1
  while (low < high) {
    const middle = (low + high + 1) >> 1
    if (run.samples[middle]![0] <= t) low = middle
    else high = middle - 1
  }
  return run.samples[low]![1]
}

// `ahead` lets the moves that have begun run on by so many milliseconds. It starts no event and changes no count.
export function stateAt(run: Run, t: number, ahead = 0): State {
  const past = run.events.filter((e) => e.t_ms <= t)

  const light: Move[] = []
  for (const e of past) {
    const to = e.step === 'panic' ? 0 : e.step === 'machine_runs' ? 1 : undefined
    if (to !== undefined && to !== (light.at(-1)?.to ?? 1)) light.push({ at: e.t_ms, to, ms: ms('ground'), ease: softly })
  }

  const server = (n: number): ServerNow => {
    const own = past.filter((e) => e.server === n)
    const last = (step: Step): RunEvent | undefined => own.findLast((e) => e.step === step)
    const panic = last('panic')
    // A server that crashes again starts again from its panic.
    const since = (step: Step): RunEvent[] => own.filter((e) => e.step === step && (!panic || e.t_ms >= panic.t_ms))
    const moves = (step: Step, to: number, time: number, ease = rises): Move[] =>
      since(step).slice(0, 1).map((e) => ({ at: e.t_ms, to, ms: time, ease }))
    const full = since('full_server').length > 0
    const runs = (e: RunEvent): boolean => e.step === 'machine_runs' && (e.server === n || (e.server === 0 && run.servers === 1))
    // Machines that run again run on a second Linux, so it woke by then, also when it was seen later or not at all. With one
    // server it is clear on which one the machine runs that answered the caller.
    const woke = past
      .filter((e) => panic && e.t_ms >= panic.t_ms && ((e.server === n && e.step === 'second_linux') || runs(e)))
      .slice(0, 1)
    // The words name the farthest step since the crash.
    const told = own.concat(past.filter((e) => e.server === 0 && runs(e))).filter((e) => !panic || e.t_ms >= panic.t_ms)
    return {
      state: woke.length > 0 ? 'second' : panic ? 'down' : 'running',
      full,
      protected: since('protected').length > 0 && own.length > 0,
      said: told.reduce<Step | 'start'>((far, e) => (rank(e.step) > rank(far) ? e.step : far), 'start'),
      // The road shows the whole line, with the kernel's own time before it.
      panic: panic?.text.replace(/^\[\s*[\d.]+\]\s*/, '') ?? '',
      fall: value(moves('panic', 1, ms('fall'), falls), t, ahead, 0),
      hit: panic !== undefined && t + ahead >= panic.t_ms + HIT_MS,
      up: value([...woke.map((e) => ({ at: e.t_ms, to: SMALL, ms: ms('rise'), ease: rises })), ...moves('full_server', 1, ms('rise'))], t, ahead, ASLEEP),
      gone: value(moves('full_server', 1, ms('ground'), evenly), t, ahead, 0),
      next: value(moves('protected', 1, ms('rise')), t, ahead, 0),
    }
  }

  const parts = run.recovery
  const recovery = parts && t >= parts.at(-1)!.end_ms - run.pause_ms ? parts.findLastIndex((part) => part.end_ms <= t) + 1 : null
  const silent = recovery === null || recovery === parts!.length ? null : Math.floor(t - parts!.at(-1)!.end_ms + run.pause_ms)
  return { count: countAt(run, t), recovery, silent, light: value(light, t, ahead, 1), servers: Array.from({ length: run.servers }, (_, i) => server(i + 1)) }
}
