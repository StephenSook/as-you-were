import { spawnSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { cpSync, existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { expect, test } from '@playwright/test'
import type { Control, Run } from '../src/data/run.ts'
import { keptIn, readFacts, readRaw, toControl } from '../scripts/build-run.ts'
import { roadHtml } from '../src/road/road.ts'
import { span } from '../src/stage/render.ts'
import { stateAt } from '../src/stage/state.ts'
import { type Asked, getAnswers, makeSamples, putAnswers, sums } from './rounds/make-sample.ts'
import { made, putRecorded } from './rounds/recorded.ts'

const site = join(import.meta.dirname, '..')
const script = join(site, 'scripts', 'build-run.ts')
const sample = join(site, 'tests', 'rounds', 'sample')

function build(...args: string[]) {
  return spawnSync(process.execPath, [script, ...args], { encoding: 'utf8', cwd: site })
}

function bytes(dir: string): Record<string, string> {
  if (!existsSync(dir)) return {}
  return Object.fromEntries(
    readdirSync(dir).sort().map((n) => [n, createHash('sha256').update(readFileSync(join(dir, n))).digest('hex')]),
  )
}

// A copy of the sample that claims to be a run. It lives in a temporary folder only.
function asRun(results: string, id: string, change?: (dir: string) => void, keepSums = false, of = sample): string {
  const dir = join(results, id)
  cpSync(of, dir, { recursive: true })
  const meta = JSON.parse(readFileSync(join(dir, 'meta.json'), 'utf8'))
  writeFileSync(join(dir, 'meta.json'), JSON.stringify({ ...meta, sample: false, run_id: id }))
  writeFileSync(join(dir, 'SHA256SUMS'), sums(dir))
  change?.(dir)
  if (!keepSums && readdirSync(dir).length > 0) writeFileSync(join(dir, 'SHA256SUMS'), sums(dir))
  return dir
}

// The same for the control.
const asControl = (results: string, id: string, change?: (dir: string) => void) =>
  asRun(results, id, change, false, join(site, 'tests', 'rounds', 'sample-plain'))

// The facts that belong to such a copy.
function factsFor(results: string, ids: string[], change: (text: string) => string = (t) => t): void {
  const at = 'site/tests/rounds/sample/verdict.json:4'
  const commit = JSON.parse(readFileSync(join(sample, 'meta.json'), 'utf8')).commit as string
  const facts = Object.fromEntries(ids.map((id) => [id, { value: 3, unit: 'rounds', n: 3, worst: 1200, commit, run: id, source_line: at }]))
  writeFileSync(join(results, 'facts.json'), change(JSON.stringify(facts)))
}

function edit(dir: string, name: string, change: (text: string) => string): void {
  writeFileSync(join(dir, name), change(readFileSync(join(dir, name), 'utf8')))
}

// The questions and answers of a folder, changed in all three files that tell of them.
function answers(dir: string, change: (rows: Asked[]) => Asked[]): void {
  const end = Number(readFileSync(join(dir, 'count.csv'), 'utf8').trim().split('\n').at(-1)!.split(',')[0])
  putAnswers(dir, change(getAnswers(dir)), end)
}

test('the committed sample folders are the generated ones', () => {
  const fresh = mkdtempSync(join(tmpdir(), 'sample-'))
  const ids = makeSamples(fresh)
  expect(readFileSync(join(fresh, 'sample-facts.json'), 'utf8')).toBe(readFileSync(join(site, 'tests', 'rounds', 'sample-facts.json'), 'utf8'))
  for (const id of ids) {
    expect(bytes(join(fresh, id))).toEqual(bytes(join(site, 'tests', 'rounds', id)))
    for (const name of readdirSync(join(fresh, id))) {
      expect(readFileSync(join(fresh, id, name), 'utf8'), `${id}/${name} says that it is a sample`).toMatch(/sample/)
    }
  }
})

test('a run folder becomes one run on one clock', () => {
  const out = mkdtempSync(join(tmpdir(), 'data-'))
  const made = build('--sample', '--out', out)
  expect(made.stderr).toBe('')
  expect(made.status).toBe(0)
  expect(readdirSync(out).sort()).toEqual(['controls.json', 'facts.json', 'sample-one.json', 'sample.json'])

  const run = JSON.parse(readFileSync(join(out, 'sample.json'), 'utf8')) as Run
  expect(run).toMatchObject({ id: 'sample', servers: 3, real: false, virtax: true, clock: 'caller', sample: true })
  expect(run.events.length).toBe(15)
  expect(run.events.map((e) => e.t_ms)).toEqual(run.events.map((e) => e.t_ms).sort((a, b) => a - b))
  expect(run.events[0]!.step).toBe('panic')
  for (const e of run.events) {
    const lines = readFileSync(join(sample, e.file), 'utf8').split('\n')
    expect(lines[e.line - 1], `${e.file} line ${e.line}`).toContain(e.text)
  }

  // The count stops once, for the pause, and goes on with the next number.
  const gaps = run.samples.slice(1).map(([t, count], i) => ({ ms: t - run.samples[i]![0], step: count - run.samples[i]![1] }))
  const long = gaps.filter((g) => g.ms > 150)
  expect(long).toEqual([{ ms: run.pause_ms, step: 1 }])
  expect(run.pause_ms).toBe(1200)
  expect(gaps.length).toBeGreaterThan(50)

  // Each sample knows its line of the raw file.
  const raw = readFileSync(join(sample, 'guest.jsonl'), 'utf8').split('\n')
  expect(run.sample_lines.length).toBe(run.samples.length)
  run.samples.forEach(([t, count], i) => expect(JSON.parse(raw[run.sample_lines[i]! - 1]!)).toMatchObject({ t_ms: t, count }))
})

test('a folder that is not a checked run is refused and nothing is written', () => {
  const results = mkdtempSync(join(tmpdir(), 'results-'))
  const out = mkdtempSync(join(tmpdir(), 'data-'))

  // First the control: the same folder, unharmed, is taken.
  asRun(results, 'run-A-good')
  factsFor(results, ['run-A-good'])
  const good = build('--results', results, '--out', out)
  expect(good.stderr).toBe('')
  expect(good.status).toBe(0)
  const before = bytes(out)
  expect(Object.keys(before)).toEqual(['controls.json', 'facts.json', 'run-A-good.json'])
  expect(JSON.parse(readFileSync(join(out, 'controls.json'), 'utf8'))).toEqual({})
  expect((JSON.parse(readFileSync(join(out, 'run-A-good.json'), 'utf8')) as Run).sample).toBe(false)

  // No answer between two times, and a caller that waits for one.
  const silent = (rows: Asked[], from: number, to: number): Asked[] =>
    rows.filter(({ t }) => t! <= from || t! > to).map((row) => (row.t === to + 100 ? { ...row, asked: Math.max(0, from + 2) } : row))
  const faults: [string, RegExp, (dir: string) => void, boolean?][] = [
    ['an empty folder', /empty/, (dir) => { rmSync(dir, { recursive: true }); mkdirSync(dir) }],
    ['a count that never changes', /never changes/, (dir) => answers(dir, (rows) => rows.map((row) => ({ ...row, count: 7 })))],
    ['a commit that git does not know', /commit/, (dir) => edit(dir, 'meta.json', (t) => t.replace(/"commit":"[0-9a-f]{40}"/, `"commit":"${'0123456789'.repeat(4)}"`))],
    ['a second clock in the events', /clock/, (dir) => edit(dir, 'events.jsonl', (t) => t.replace('"step":"second_linux"', '"clock":"server","step":"second_linux"'))],
    ['another clock for the whole run', /clock/, (dir) => edit(dir, 'meta.json', (t) => t.replace('"clock":"caller"', '"clock":"server"'))],
    ['no verdict', /verdict/, (dir) => rmSync(join(dir, 'verdict.json'))],
    ['one checker that says FAIL', /verdict/, (dir) => edit(dir, 'verdict.json', (t) => t.replace('"go": "PASS"', '"go": "FAIL"'))],
    ['an event whose line does not hold its text', /does not hold/, (dir) => edit(dir, 'console-2.log', (t) => t.replace('Kernel panic', 'Kernel picnic'))],
    ['a count that goes on with the wrong number', /goes on/, (dir) => answers(dir, (rows) => rows.map((row) => (row.t === 5200 ? { ...row, count: row.count + 1 } : row)))],
    ['a count that goes back', /count goes back at/, (dir) => answers(dir, (rows) => rows.map((row) => (row.t === 900 ? { ...row, count: 1 } : row)))],
    ['answers that go back in time', /back in time/, (dir) => answers(dir, (rows) => rows.map((row) => (row.t === 900 ? { ...row, asked: 700, t: 700 } : row)))],
    ['a silence without a crash', /without a crash/, (dir) => answers(dir, (rows) => silent(rows, 8000, 8600))],
    ['a silence at the end of the run, after a good comeback', /ends in a silence/, (dir) => answers(dir, (rows) => rows.map(({ t, ...row }) => (t! < 9900 ? { ...row, t } : row)).slice(0, -1))],
    ['no answer at the start of the run', /starts in a silence/, (dir) => answers(dir, (rows) => silent(rows, -100, 600))],
    ['an answer to another question', /does not answer/, (dir) => edit(dir, 'guest.jsonl', (t) => t.replace('"count":1240', '"count":1241'))],
    ['a table that says another count than the answers', /count\.csv line 5 says something else/, (dir) => edit(dir, 'count.csv', (t) => t.replace(/^200,\d+$/m, '200,1276'))],
    ['a table that hides an answer', /count\.csv line 5 says something else/, (dir) => edit(dir, 'count.csv', (t) => t.replace(/^200,\d+$/m, '200,'))],
    ['a table that ends before the answers do', /no row for the answers/, (dir) => edit(dir, 'count.csv', (t) => t.replace(/^10000,\d+\n/m, ''))],
    ['checkers that measured another silence', /checkers say.*1300 ms.*1200 ms/, (dir) => edit(dir, 'verdict.json', (t) => t.replace('"go": "PASS"', '"go": "PASS", "silence_ms": 1300'))],
    ['a file changed after the sums were written', /SHA256SUMS/, (dir) => edit(dir, 'console-1.log', (t) => t + 'one more line\n'), true],
    ['a sample among the runs', /sample/, (dir) => edit(dir, 'meta.json', (t) => t.replace('"sample":false', '"sample":true'))],
  ]
  for (const [name, reason, change, keepSums] of faults) {
    rmSync(join(results, 'run-B-bad'), { recursive: true, force: true })
    asRun(results, 'run-B-bad', change, keepSums)
    const bad = build('--results', results, '--out', out)
    expect(bad.status, name).toBe(1)
    expect(bad.stderr, name).toMatch(reason)
    expect(bad.stderr, name).toContain('run-B-bad')
    expect(bytes(out), name).toEqual(before)
    console.log(`${name}: ${bad.stderr.trim()}`)
  }
  console.log(`refusals checked: ${faults.length}`)

  // The facts file is held to the same rule.
  rmSync(join(results, 'run-B-bad'), { recursive: true, force: true })
  const wrong: [string, RegExp, (text: string) => string][] = [
    ['no facts file', /facts\.json: it is not there/, () => ''],
    ['a fact with more passes than rounds', /has no value of n/, (t) => t.replace('"value":3', '"value":4')],
    ['a fact that points to no line', /points to a line/, (t) => t.replace('verdict.json:4', 'verdict.json:400')],
    ['a fact about a run that is not there', /not among the runs/, (t) => t.replace('"run":"run-A-good"', '"run":"run-Z"')],
    ['a fact of a run that names no folder', /not the folder of a run/, (t) => t.replace('"run":"run-A-good"', '"run":"bash tests/run.sh"')],
    ['a longest pause that is shorter than the one of its run', /longest pause was 1100 ms.*1200 ms/, (t) => t.replace('"worst":1200', '"worst":1100')],
    ['a sample fact', /is a sample/, (t) => t.replace('"value":3', '"sample":true,"value":3')],
  ]
  for (const [name, reason, change] of wrong) {
    factsFor(results, ['run-A-good'], change)
    if (name === 'no facts file') rmSync(join(results, 'facts.json'))
    const bad = build('--results', results, '--out', out)
    expect(bad.status, name).toBe(1)
    expect(bad.stderr, name).toMatch(reason)
    expect(bytes(out), name).toEqual(before)
  }
  console.log(`facts refusals checked: ${wrong.length}`)
})

// Answers wait for each other on the way: a caller in another town gets some of them in one millisecond.
test('two answers in the same millisecond are taken as they came', () => {
  const results = mkdtempSync(join(tmpdir(), 'results-'))
  const out = mkdtempSync(join(tmpdir(), 'data-'))
  asRun(results, 'run-1', (dir) => answers(dir, (rows) => rows.map((row) => (row.t === 900 ? { ...row, asked: 800, t: 800 } : row))))
  factsFor(results, ['run-1'])
  const made = build('--results', results, '--out', out)
  expect(made.stderr).toBe('')
  const run = JSON.parse(readFileSync(join(out, 'run-1.json'), 'utf8')) as Run
  expect(run.samples.filter(([t]) => t === 800).length).toBe(2)
})

test('a run is held to its own pace, and to a panic that was asked for shortly before the silence', () => {
  const results = mkdtempSync(join(tmpdir(), 'results-'))
  const out = mkdtempSync(join(tmpdir(), 'data-'))
  const first = (ms: number) => (dir: string) => edit(dir, 'events.jsonl', (t) => t.replace('"t_ms":4003', `"t_ms":${ms}`).replace('"t_ms":4011', `"t_ms":${ms}`).replace('"t_ms":4019', `"t_ms":${ms}`))
  // A caller that asks every 200 ms, and one that rests for a while before it asks again.
  const slow = (dir: string) => answers(dir, (rows) => rows.filter(({ t }) => (t! / 100) % 2 === 0))
  const rest = (dir: string) => answers(dir, (rows) => rows.filter(({ t }) => t! <= 8000 || t! >= 8900))
  const cases: [string, RegExp | null, (dir: string) => void][] = [
    ['a panic asked for 500 ms before the last answer', null, first(3500)],
    ['a panic asked for 1,100 ms before the last answer', /without a crash/, first(2900)],
    ['an answer every 200 ms', null, slow],
    ['a caller that asks nothing for 800 ms', null, rest],
  ]
  for (const [name, refusal, change] of cases) {
    rmSync(join(results, 'run-A'), { recursive: true, force: true })
    asRun(results, 'run-A', change)
    factsFor(results, ['run-A'])
    const made = build('--results', results, '--out', out)
    if (refusal) expect(made.stderr, name).toMatch(refusal)
    else expect(made.stderr, name).toBe('')
    expect(made.status, name).toBe(refusal ? 1 : 0)
    if (!refusal) expect((JSON.parse(readFileSync(join(out, 'run-A.json'), 'utf8')) as Run).pause_ms, name).toBe(1200)
  }
})

test('a control that failed is kept with its verdict and its role, apart from the runs', () => {
  const results = mkdtempSync(join(tmpdir(), 'results-'))
  const out = mkdtempSync(join(tmpdir(), 'data-'))
  const facts = (change: (text: string) => string = (t) => t) =>
    factsFor(results, ['run-A-good', 'run-plain'], (t) => change(t.replace(/("run-plain":\{)"value":3/, '$1"must_fail":true,"value":0')))

  asRun(results, 'run-A-good')
  asControl(results, 'run-plain')
  facts()
  const good = build('--results', results, '--out', out)
  expect(good.stderr).toBe('')
  expect(good.status).toBe(0)
  // No file of its own: a page takes each file of a run for a run.
  expect(readdirSync(out).sort()).toEqual(['controls.json', 'facts.json', 'run-A-good.json'])
  const controls = JSON.parse(readFileSync(join(out, 'controls.json'), 'utf8')) as Record<string, Control>
  expect(Object.keys(controls)).toEqual(['run-plain'])
  const control = controls['run-plain']!
  expect(control).toMatchObject({ id: 'run-plain', role: 'control', verdict: 'FAIL', virtax: true, sample: false })
  expect(control).not.toHaveProperty('pause_ms')
  // The last answer before the silence, and the end of the recording: the rows of the raw file say both.
  const csv = readFileSync(join(results, 'run-plain', 'count.csv'), 'utf8').trim().split('\n')
  const [lastTime, lastCount] = csv.filter((row) => /^\d+,\d+$/.test(row)).at(-1)!.split(',').map(Number)
  expect(control.samples.at(-1)).toEqual([lastTime, lastCount])
  expect(control.silence).toEqual({ from: lastTime, to: Number(csv.at(-1)!.split(',')[0]), ms: Number(csv.at(-1)!.split(',')[0]) - lastTime!, back: null })
  const before = bytes(out)

  const pass = (name: string) => (dir: string) => edit(dir, 'verdict.json', (t) => t.replace(`"${name}": "FAIL"`, `"${name}": "PASS"`))
  // After the crash the caller waits. An answer comes after all, and then perhaps one more.
  const answer = (...more: [number, number][]) => (dir: string) => answers(dir, (rows) => {
    const waits = rows.at(-1)!.asked
    return [...rows.slice(0, -1), ...more.map(([t, count], i) => ({ asked: i === 0 ? waits : more[i - 1]![0], t, count }))]
  })
  const faults: [string, RegExp, (dir: string) => void][] = [
    ['a control that one checker passes', /control.*python/, pass('python')],
    ['a control that the other checker passes', /control.*go/, pass('go')],
    ['a control that was seen to pass', /control.*observed/, (dir) => edit(dir, 'meta.json', (t) => t.replace('"observed":"FAIL"', '"observed":"PASS"'))],
    ['a failed run that was not meant to fail', /verdict of the python checker is not PASS/, (dir) => edit(dir, 'meta.json', (t) => t.replace(',"expected":"FAIL"', ''))],
    ['a run that says something else about what it expects', /expected/, (dir) => edit(dir, 'meta.json', (t) => t.replace('"expected":"FAIL"', '"expected":"MAYBE"'))],
    ['a control whose count goes on after the crash', /goes on/, answer([4500, lastCount! + 1])],
    ['a control without a silence', /no silence/, (dir) => answers(dir, (rows) => rows.slice(0, -1))],
    ['a control whose commit git does not know', /commit/, (dir) => edit(dir, 'meta.json', (t) => t.replace(/"commit":"[0-9a-f]{40}"/, `"commit":"${'0123456789'.repeat(4)}"`))],
  ]
  for (const [name, reason, change] of faults) {
    rmSync(join(results, 'run-plain'), { recursive: true, force: true })
    asControl(results, 'run-plain', change)
    const bad = build('--results', results, '--out', out)
    expect(bad.status, name).toBe(1)
    expect(bad.stderr, name).toMatch(reason)
    expect(bad.stderr, name).toContain('run-plain')
    expect(bytes(out), name).toEqual(before)
  }

  // A machine that starts again counts from its beginning. That is a failed control too.
  rmSync(join(results, 'run-plain'), { recursive: true, force: true })
  asControl(results, 'run-plain', answer([8900, 1], [9000, 3]))
  expect(build('--results', results, '--out', out).status).toBe(0)
  const again = (JSON.parse(readFileSync(join(out, 'controls.json'), 'utf8')) as Record<string, Control>)['run-plain']!
  expect(again.silence).toEqual({ from: lastTime, to: 8900, ms: 8900 - lastTime!, back: 1 })

  // The facts may not mix the two.
  const mixed: [string, RegExp, (text: string) => string][] = [
    ['a fact of ours that names the control', /control/, (t) => t.replace('"run":"run-A-good"', '"run":"run-plain"')],
    ['a control that names a run of ours', /not among the controls/, (t) => t.replace('"run":"run-plain"', '"run":"run-A-good"')],
  ]
  for (const [name, reason, change] of mixed) {
    facts(change)
    const bad = build('--results', results, '--out', out)
    expect(bad.status, name).toBe(1)
    expect(bad.stderr, name).toMatch(reason)
  }

  // Controls alone are not a run.
  rmSync(join(results, 'run-A-good'), { recursive: true })
  const alone = build('--results', results, '--out', out)
  expect(alone.status).toBe(1)
  expect(alone.stderr).toMatch(/no run/)
})

test('a round in the form of the recorded ones is taken, and its times are exact', () => {
  const results = mkdtempSync(join(tmpdir(), 'results-'))
  const out = mkdtempSync(join(tmpdir(), 'data-'))
  const { commit } = JSON.parse(readFileSync(join(sample, 'meta.json'), 'utf8')) as { commit: string }
  const dir = putRecorded(results, 'run-1', { commit })
  factsFor(results, ['run-1'], (t) => t.replace('"worst":1200', `"worst":${made.back - made.last}`))
  const built = build('--results', results, '--out', out)
  expect(built.stderr).toBe('')
  const run = JSON.parse(readFileSync(join(out, 'run-1.json'), 'utf8')) as Run
  expect(run).toMatchObject({ pause_ms: made.back - made.last, silences: [[made.last, made.back]], sample: false })

  // The caller has the first answer after the silence long before its last word on the round. The new kernel is the second Linux.
  const lines = readFileSync(join(dir, 'guest.jsonl'), 'utf8').split('\n')
  expect(run.events.map((e) => [e.step, e.t_ms, e.server])).toEqual([['panic', made.panic, 1], ['machine_runs', made.back, 0], ['second_linux', made.seen, 1]])
  const back = run.events[1]!
  expect(back.file).toBe('guest.jsonl')
  expect(JSON.parse(lines[back.line - 1]!)).toMatchObject({ t_ms: made.back, count: back.count })
  expect(lines[back.line - 1]).toContain(back.text)
  expect(back.count).toBe(run.samples.findLast(([t]) => t <= made.last)![1] + 1)

  // Before the press the server stands. What its words say never goes back, and it rises once.
  const { from, to } = span(run)
  expect(stateAt(run, from, Infinity).servers[0]).toMatchObject({ state: 'running', said: 'start', fall: 0 })
  const said: string[] = []
  let up = 0
  for (let t = from; t <= to; t++) {
    const [server] = stateAt(run, t).servers
    if (said.at(-1) !== server!.said) said.push(server!.said)
    expect(server!.up, `at ${t} ms`).toBeGreaterThanOrEqual(up - 0.05)
    up = Math.max(up, server!.up)
  }
  expect(said).toEqual(['start', 'panic', 'machine_runs'])
  expect(stateAt(run, made.back - 1, Infinity)).toMatchObject({ light: 0 })
  expect(stateAt(run, made.back, Infinity)).toMatchObject({ light: 1 })
  // It did not wake at the time at which it was seen.
  expect(roadHtml(run, 'r', { proof: true })).toContain('<h3>Second Linux seen</h3>')
  expect(roadHtml(run, 'r', { proof: true })).not.toContain('Second Linux woke')

  // The same round with an answer that is lost.
  rmSync(dir, { recursive: true })
  putRecorded(results, 'run-1', { commit }, (rows) => rows.map((row) => (row.t! >= made.back ? { ...row, count: row.count + 1 } : row)))
  expect(build('--results', results, '--out', out).stderr).toMatch(/goes on with/)
})

// The newest control of the repository and its facts, as they are. Each link that the page makes of them leads to a line.
test('the recorded control and the facts of this repository are taken', () => {
  const repo = join(site, '..')
  const dir = join(repo, 'results', 'run-plain')
  const git = (...args: string[]) => spawnSync('git', args, { cwd: repo, encoding: 'utf8' })
  const known = (commit: string) => git('cat-file', '-e', `${commit}^{commit}`).status === 0
  const kept = keptIn(repo)
  const at = kept(dir)!
  expect(at).toMatch(/^[0-9a-f]{40}$/)
  const control = toControl(readRaw(dir), false, known, at)
  expect(control).toMatchObject({ id: 'run-plain', verdict: 'FAIL', kept: at })
  const raw = git('show', `${at}:results/run-plain/guest.jsonl`).stdout.split('\n')
  expect(control.samples.length).toBeGreaterThan(5)
  control.samples.forEach(([, count], i) => expect(JSON.parse(raw[control.sample_lines[i]! - 1]!)).toMatchObject({ count }))

  const facts = readFacts(join(repo, 'results', 'facts.json'), false, repo, known, kept)
  expect(facts['control-plain']).toMatchObject({ run: 'run-plain', must_fail: true })
  // Numbers that no round gave are in the same file, and not on the page.
  const all = Object.keys(JSON.parse(readFileSync(join(repo, 'results', 'facts.json'), 'utf8')) as object)
  expect(all.length).toBeGreaterThan(Object.keys(facts).length)
  for (const { kept: held, source_line } of Object.values(facts)) {
    const [path, line] = source_line.split(':') as [string, string]
    expect(git('show', `${held}:${path}`).stdout.split('\n').length).toBeGreaterThan(Number(line) - 1)
  }

  // What git does not hold has no link.
  const extra = join(repo, 'results', 'run-not-committed')
  mkdirSync(extra)
  writeFileSync(join(extra, 'meta.json'), '{}')
  try {
    expect(kept(extra)).toBe(null)
  } finally {
    rmSync(extra, { recursive: true })
  }
})

test('without a run nothing is built, and a sample is never taken for one', () => {
  const results = mkdtempSync(join(tmpdir(), 'results-'))
  const out = mkdtempSync(join(tmpdir(), 'data-'))
  const none = build('--results', results, '--out', out)
  expect(none.status).toBe(1)
  expect(none.stderr).toMatch(/no run/)

  cpSync(sample, join(results, 'run-A-sample'), { recursive: true })
  const taken = build('--results', results, '--out', out)
  expect(taken.status).toBe(1)
  expect(taken.stderr).toMatch(/sample/)
  expect(bytes(out)).toEqual({})
})
