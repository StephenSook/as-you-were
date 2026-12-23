import { spawnSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { cpSync, existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { expect, test } from '@playwright/test'
import type { Control, Run } from '../src/data/run.ts'
import { makeSamples, sums } from './rounds/make-sample.ts'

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
  const csv = readFileSync(join(sample, 'count.csv'), 'utf8').split('\n')
  expect(run.sample_lines.length).toBe(run.samples.length)
  run.samples.forEach(([t, count], i) => expect(csv[run.sample_lines[i]! - 1]).toBe(`${t},${count}`))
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

  const faults: [string, RegExp, (dir: string) => void, boolean?][] = [
    ['an empty folder', /empty/, (dir) => { rmSync(dir, { recursive: true }); mkdirSync(dir) }],
    ['a count that never changes', /never changes/, (dir) => edit(dir, 'count.csv', (t) => t.replace(/^(\d+),\d+$/gm, '$1,7'))],
    ['a commit that git does not know', /commit/, (dir) => edit(dir, 'meta.json', (t) => t.replace(/"commit":"[0-9a-f]{40}"/, `"commit":"${'0123456789'.repeat(4)}"`))],
    ['a second clock in the events', /clock/, (dir) => edit(dir, 'events.jsonl', (t) => t.replace('"step":"second_linux"', '"clock":"server","step":"second_linux"'))],
    ['another clock for the whole run', /clock/, (dir) => edit(dir, 'meta.json', (t) => t.replace('"clock":"caller"', '"clock":"server"'))],
    ['no verdict', /verdict/, (dir) => rmSync(join(dir, 'verdict.json'))],
    ['one checker that says FAIL', /verdict/, (dir) => edit(dir, 'verdict.json', (t) => t.replace('"go": "PASS"', '"go": "FAIL"'))],
    ['an event whose line does not hold its text', /does not hold/, (dir) => edit(dir, 'console-2.log', (t) => t.replace('Kernel panic', 'Kernel picnic'))],
    ['a count that goes on with the wrong number', /goes on/, (dir) => edit(dir, 'count.csv', (t) => t.replace('5200,2681', '5200,2682'))],
    ['a count that goes back in time', /back in time/, (dir) => edit(dir, 'count.csv', (t) => t.replace(/^900,/m, '700,'))],
    ['a silence without a crash', /without a crash/, (dir) => edit(dir, 'count.csv', (t) => t.replace(/^(8[1-4]00),\d+$/gm, '$1,'))],
    ['a silence at the end of the run, after a good comeback', /ends in a silence/, (dir) => edit(dir, 'count.csv', (t) => t.replace(/^(9[5-9]00|10000),\d+$/gm, '$1,'))],
    ['no answer at the start of the run', /starts in a silence/, (dir) => edit(dir, 'count.csv', (t) => t.replace(/^0,\d+$/m, '0,'))],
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
  asRun(results, 'run-1', (dir) => edit(dir, 'count.csv', (t) => t.replace(/^900,/m, '800,')))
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
  // A caller that asks every 200 ms has a row without an answer after each answer.
  const slow = (dir: string) => edit(dir, 'count.csv', (t) => t.replace(/^(\d+)100,\d+$|^(\d*[13579])00,\d+$/gm, (row) => `${row.split(',')[0]},`))
  const cases: [string, RegExp | null, (dir: string) => void][] = [
    ['a panic asked for 500 ms before the last answer', null, first(3500)],
    ['a panic asked for 1,100 ms before the last answer', /without a crash/, first(2900)],
    ['an answer every 200 ms', null, slow],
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
  const answer = (row: string) => (dir: string) => edit(dir, 'count.csv', (t) => t.replace(new RegExp(`^${row.split(',')[0]},$`, 'm'), row))
  const faults: [string, RegExp, (dir: string) => void][] = [
    ['a control that one checker passes', /control.*python/, pass('python')],
    ['a control that the other checker passes', /control.*go/, pass('go')],
    ['a control that was seen to pass', /control.*observed/, (dir) => edit(dir, 'meta.json', (t) => t.replace('"observed":"FAIL"', '"observed":"PASS"'))],
    ['a failed run that was not meant to fail', /verdict of the python checker is not PASS/, (dir) => edit(dir, 'meta.json', (t) => t.replace(',"expected":"FAIL"', ''))],
    ['a run that says something else about what it expects', /expected/, (dir) => edit(dir, 'meta.json', (t) => t.replace('"expected":"FAIL"', '"expected":"MAYBE"'))],
    ['a control whose count goes on after the crash', /goes on/, answer(`4500,${lastCount! + 1}`)],
    ['a control without a silence', /no silence/, (dir) => edit(dir, 'count.csv', (t) => t.replace(/^\d+,\n/gm, ''))],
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
  asControl(results, 'run-plain', (dir) => {
    answer('8900,1')(dir)
    answer('9000,3')(dir)
  })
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
