// The state of the scene as a function of the run's own time. The button and the scroll both only choose the time.
import { execFileSync } from 'node:child_process'
import { mkdtempSync, readFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { expect, test } from '@playwright/test'
import type { Run } from '../src/data/run.ts'
import { span, wordAt } from '../src/stage/render.ts'
import { stateAt, type State } from '../src/stage/state.ts'

const site = join(import.meta.dirname, '..')
const data = mkdtempSync(join(tmpdir(), 'state-'))
execFileSync(process.execPath, [join(site, 'scripts', 'build-run.ts'), '--sample', '--out', data], { cwd: site })
const fixture = (id: string) => JSON.parse(readFileSync(join(data, `${id}.json`), 'utf8')) as Run

const run = fixture('three')
// The answers as the file of the round holds them.
const rows = readFileSync(join(site, '..', run.folder, run.answers), 'utf8').split('\n').filter(Boolean)
  .map((line) => JSON.parse(line) as { t_ms: number; count: number })
const at = (of: Run, step: string, server?: number) => of.events.find((e) => e.step === step && (server ?? e.server) === e.server)!.t_ms

test('the count is the last answer that the caller had, at every millisecond of the run', () => {
  let checked = 0
  for (let t = rows[0]!.t_ms; t <= rows.at(-1)!.t_ms; t += 7) {
    const last = rows.findLast((row) => row.t_ms <= t)!
    expect(stateAt(run, t).count, `at ${t} ms`).toBe(last.count)
    checked += 1
  }
  expect(checked).toBeGreaterThan(1000)
})

test('the same time gives the same state, in whatever order the times are asked for', () => {
  const times = Array.from({ length: 401 }, (_, i) => 3500 + i * 13)
  const forward = times.map((t) => JSON.stringify(stateAt(run, t)))
  const back = [...times].reverse().map((t) => JSON.stringify(stateAt(run, t))).reverse()
  expect(back).toEqual(forward)
  // Not one picture for all of them.
  expect(new Set(forward).size).toBeGreaterThan(100)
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
  // Only one of the two rounds goes on until the full server is back.
  const one = fixture('one')
  const end = stateAt(one, one.samples.at(-1)![0], Infinity)
  expect(end.servers.every((server) => server.full && server.protected && server.up === 1 && server.gone === 1 && server.next === 1)).toBe(true)
  expect(rest(run.samples.at(-1)![0]).servers.some((server) => server.full || server.protected)).toBe(false)
})

// Server 1 of the three has no machine. Without an event of its own it would say to the end that its second Linux woke.
test('at the end of a run each server says what runs on it again, also the one without a machine', () => {
  const end = stateAt(run, run.samples.at(-1)![0], Infinity)
  expect(end.servers.map((server) => server.said)).toEqual(['virtax_runs', 'machine_runs', 'machine_runs'])
  expect(end.servers.map((server, i) => wordAt(run, server.said, i + 1))).toEqual(['virtax runs again', 'Machines run again', 'Machines run again'])
  expect([1, 2, 3].map((n) => wordAt(run, 'panic', n))).toEqual(['Crashed. No machine here.', 'Crashed. Memory still on.', 'Crashed. Memory still on.'])
  // It is not said before it was seen, and it does not bring the light back.
  const t = at(run, 'virtax_runs', 1)
  expect(stateAt(run, t - 1).servers[0]!.said).toBe('second_linux')
  const alone = { ...run, events: run.events.filter((e) => e.step !== 'machine_runs') }
  expect(stateAt(alone, t, Infinity).light).toBe(0)
})

test('a run with one server and a run with the caller as a source work the same', () => {
  const one = fixture('one')
  expect(stateAt(one, at(one, 'panic') + 600).servers).toHaveLength(1)
  const outside = { ...one, events: one.events.map((e) => (e.step === 'machine_runs' ? { ...e, server: 0 } : e)) }
  const t = at(one, 'machine_runs')
  expect(stateAt(outside, t - 1, Infinity).light).toBe(0)
  expect(stateAt(outside, t, Infinity).light).toBe(1)
  // With one server it is clear which one the caller means.
  expect(stateAt(outside, t).servers[0]!.said).toBe('machine_runs')
})

// A recorded panic has the time at which its line was seen, or that of the order to crash. The last answers can come after both.
test('before the press nothing has fallen, also when answers came after the panic', () => {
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
  const one = fixture('one')
  const outside = { ...one, events: one.events.map((e) => (e.step === 'machine_runs' ? { ...e, server: 0 } : e)) }
  expect(stateAt(silent(outside), at(one, 'machine_runs'), Infinity).servers[0]!.state).toBe('second')
})
