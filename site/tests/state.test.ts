// The state of the scene as a function of the run's own time. The button and the scroll both only choose the time.
import { existsSync, readFileSync, readdirSync } from 'node:fs'
import { join } from 'node:path'
import { expect, test } from '@playwright/test'
import type { Run, RunEvent } from '../src/data/run.ts'
import { span } from '../src/stage/render.ts'
import { stateAt, type State } from '../src/stage/state.ts'

// The fixture as the build reads it: rows with a count are answers, rows without one are moments without an answer.
function fixture(id: string): { run: Run; rows: [number, number | null][] } {
  const dir = join(import.meta.dirname, 'rounds', id)
  const rows = readFileSync(join(dir, 'count.csv'), 'utf8').split('\n').filter((line) => /^\d/.test(line)).map((line) => {
    const [t, count] = line.split(',')
    return [Number(t), count === '' ? null : Number(count)] as [number, number | null]
  })
  const events = readFileSync(join(dir, 'events.jsonl'), 'utf8').split('\n').filter(Boolean).map((line) => JSON.parse(line) as RunEvent)
  events.sort((a, b) => a.t_ms - b.t_ms)
  const servers = Math.max(...events.map((e) => e.server))
  return { rows, run: { id, servers, events, samples: rows.filter((row) => row[1] !== null) } as unknown as Run }
}

const at = (run: Run, step: string, server = 1) => run.events.find((e) => e.step === step && e.server === server)!.t_ms
const { run, rows } = fixture('sample')

test('the count is the last answer that the caller had, at every millisecond of the run', () => {
  expect(existsSync(join(import.meta.dirname, 'rounds', 'sample'))).toBe(true)
  expect(readdirSync(join(import.meta.dirname, 'rounds')).length).toBeGreaterThan(1)
  let checked = 0
  for (let t = rows[0]![0]; t <= rows.at(-1)![0]; t += 7) {
    const last = rows.filter((row) => row[0] <= t && row[1] !== null).at(-1)!
    expect(stateAt(run, t).count, `at ${t} ms`).toBe(last[1])
    checked += 1
  }
  expect(checked).toBeGreaterThan(1000)
})

test('the same time gives the same state, in whatever order the times are asked for', () => {
  const times = Array.from({ length: 401 }, (_, i) => 3500 + i * 13)
  const forward = times.map((t) => JSON.stringify(stateAt(run, t)))
  const back = [...times].reverse().map((t) => JSON.stringify(stateAt(run, t))).reverse()
  expect(back).toEqual(forward)
  expect(new Set(forward).size).toBeGreaterThan(200)
})

test('a server falls at its own panic and the number stands still until the first answer after it', () => {
  for (const n of [1, 2, 3]) {
    const t = at(run, 'panic', n)
    expect(stateAt(run, t - 1).servers[n - 1]).toMatchObject({ state: 'running', fall: 0, up: stateAt(run, 0).servers[0]!.up })
    expect(stateAt(run, t).servers[n - 1]!.state).toBe('down')
    expect(stateAt(run, t + 330).servers[n - 1]!.fall).toBeGreaterThan(0.95)
    expect(stateAt(run, t + 330).servers[n - 1]!.up).toBe(stateAt(run, 0).servers[0]!.up)
  }
  const silence = [at(run, 'panic'), 4300, 4611, 4700, 5199].map((t) => stateAt(run, t).count)
  expect(new Set(silence).size).toBe(1)
  expect(stateAt(run, 5200).count).toBe(silence[0]! + 1)
})

test('the fall has two bounces, and each is smaller than the one before', () => {
  const from = at(run, 'panic')
  const fall = Array.from({ length: 561 }, (_, i) => stateAt(run, from + i).servers[0]!.fall)
  const lifts: number[] = []
  let low = 1
  let hit = false
  for (const f of fall) {
    // The curve is asked once a millisecond, so its peaks are met to a thousandth.
    if (f > 0.9985) {
      if (hit && low < 0.998) lifts.push(1 - low)
      hit = true
      low = 1
    } else if (hit) low = Math.min(low, f)
  }
  expect(lifts.length).toBe(2)
  expect(lifts[0]!).toBeGreaterThan(lifts[1]! * 2)
  expect(lifts[0]!).toBeLessThan(0.12)
})

test('the light goes into the memory at the crash and comes out of it when the machines run', () => {
  const light = (t: number) => stateAt(run, t).light
  expect(light(at(run, 'panic') - 1)).toBe(1)
  expect(light(at(run, 'panic') + 500)).toBe(0)
  expect(light(at(run, 'machine_runs') - 1)).toBe(0)
  expect(light(at(run, 'machine_runs') + 500)).toBe(1)
  // It is one amount: on the way in it only gets less, on the way out only more.
  const way = (from: number) => Array.from({ length: 43 }, (_, i) => light(from + i * 10))
  expect(way(at(run, 'panic'))).toEqual(way(at(run, 'panic')).sort((a, b) => b - a))
  expect(way(at(run, 'machine_runs'))).toEqual(way(at(run, 'machine_runs')).sort((a, b) => a - b))
})

test('a run that rests ends the moves that have begun, and starts none', () => {
  const rest = (t: number): State => stateAt(run, t, Infinity)
  const down = rest(at(run, 'panic', 3))
  expect(down.servers.map((server) => server.fall)).toEqual([1, 1, 1])
  expect(down.light).toBe(0)
  expect(down.count).toBe(stateAt(run, at(run, 'panic', 3)).count)
  expect(down.servers.map((server) => server.state)).toEqual(['down', 'down', 'down'])
  expect(rest(at(run, 'panic') - 1)).toEqual(stateAt(run, at(run, 'panic') - 1))
  expect(rest(at(run, 'second_linux')).servers.map((server) => server.state)).toEqual(['second', 'down', 'down'])
  const end = rest(run.samples.at(-1)![0])
  expect(end.servers.every((server) => server.full && server.protected && server.up === 1 && server.gone === 1 && server.next === 1)).toBe(true)
})

test('a run with one server and a run with the caller as a source work the same', () => {
  const one = fixture('sample-one').run
  expect(stateAt(one, at(one, 'panic') + 600).servers).toHaveLength(1)
  const outside = { ...one, events: one.events.map((e) => (e.step === 'machine_runs' ? { ...e, server: 0 } : e)) }
  const t = at(one, 'machine_runs')
  expect(stateAt(outside, t - 1, Infinity).light).toBe(0)
  expect(stateAt(outside, t, Infinity).light).toBe(1)
  // With one server it is clear which one the caller means.
  expect(stateAt(outside, t).servers[0]!.said).toBe('machine_runs')
})

// A recorded panic has the time at which it was asked for. The last answers come after that.
test('before the press nothing has fallen, also when answers came after the crash was asked for', () => {
  const pause_ms = 1200
  for (const earlier of [0, 300, 900]) {
    const events = run.events.map((e) => (e.step === 'panic' ? { ...e, t_ms: e.t_ms - earlier } : e))
    const real = { ...run, events, pause_ms, silences: [[4000, 4000 + pause_ms]] } as Run
    const { lead, from } = span(real)
    expect(from).toBeGreaterThan(lead)
    const waits = stateAt(real, from, Infinity)
    expect(waits.light, `${earlier} ms`).toBe(1)
    expect(waits.servers.map((server) => server.state), `${earlier} ms`).toEqual(['running', 'running', 'running'])
  }
})

test('machines that run again stand on a second Linux, also when the run does not say when it woke', () => {
  const silent = (of: Run): Run => ({ ...of, events: of.events.filter((e) => e.step !== 'second_linux') })
  const t = at(run, 'machine_runs', 2)
  expect(stateAt(silent(run), t - 1, Infinity).servers[1]!.state).toBe('down')
  expect(stateAt(silent(run), t, Infinity).servers[1]).toMatchObject({ state: 'second', up: stateAt(run, t, Infinity).servers[1]!.up, said: 'machine_runs' })
  // The caller sees only that the machines run. With one server it is clear which one that is.
  const one = fixture('sample-one').run
  const outside = { ...one, events: one.events.map((e) => (e.step === 'machine_runs' ? { ...e, server: 0 } : e)) }
  expect(stateAt(silent(outside), at(one, 'machine_runs'), Infinity).servers[0]!.state).toBe('second')
})
