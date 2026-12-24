import { spawnSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { cpSync, existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { expect, test } from '@playwright/test'
import { type Counted, isRun, type Run, type Tally } from '../src/data/run.ts'
import { keptIn } from '../scripts/build-run.ts'
import { alone, type Asked, caller, cluster, count, guest, makeSample, put, single } from './rounds/make-sample.ts'

const site = join(import.meta.dirname, '..')
const sample = join(site, 'tests', 'rounds', 'sample')
const rounds = JSON.parse(readFileSync(join(site, 'rounds.json'), 'utf8')) as Record<string, { ours: string; plain: string }>

const temp = (name: string) => mkdtempSync(join(tmpdir(), `${name}-`))
const build = (...args: string[]) => spawnSync(process.execPath, [join(site, 'scripts', 'build-run.ts'), ...args], { encoding: 'utf8', cwd: site })

function files(dir: string, under = ''): string[] {
  return readdirSync(join(dir, under), { withFileTypes: true }).flatMap((entry) => {
    const path = under ? `${under}/${entry.name}` : entry.name
    return entry.isDirectory() ? files(dir, path) : [path]
  }).sort()
}
const bytes = (dir: string): Record<string, string> =>
  Object.fromEntries(files(dir).map((name) => [name, createHash('sha256').update(readFileSync(join(dir, name))).digest('hex')]))

function edit(dir: string, name: string, change: (text: string) => string): void {
  const was = readFileSync(join(dir, name), 'utf8')
  const now = change(was)
  expect(now, `the fault for ${name} changes it`).not.toBe(was)
  writeFileSync(join(dir, name), now)
}

// A copy of the sample that claims to be recorded. It lives in a temporary folder only.
function copy(): string {
  const results = temp('results')
  cpSync(sample, results, { recursive: true })
  for (const name of files(results)) {
    const text = readFileSync(join(results, name), 'utf8')
    writeFileSync(join(results, name), text.replace(/"sample": ?true/g, '"sample":false').replaceAll('site/tests/rounds/sample/', 'results/'))
  }
  return results
}

const load = (dir: string, id: string) => JSON.parse(readFileSync(join(dir, `${id}.json`), 'utf8')) as Run

test('the committed sample is the generated one, and every file of it says that it is one', () => {
  const fresh = temp('sample')
  makeSample(fresh)
  expect(bytes(fresh)).toEqual(bytes(sample))
  for (const name of files(fresh)) expect(readFileSync(join(fresh, name), 'utf8'), name).toMatch(/sample/)
})

test('the folders of the rounds are named in one place', () => {
  expect(Object.keys(rounds).sort()).toEqual(['one', 'one-of-three', 'three'])
  const named = Object.values(rounds).flatMap(({ ours, plain }) => [ours, plain])
  for (const name of files(join(site, 'src')).map((file) => join('src', file)).concat('vite.config.ts', 'scripts/rounds.ts')) {
    for (const folder of named) expect(readFileSync(join(site, name), 'utf8'), `${name} does not name ${folder}`).not.toContain(folder)
  }
})

test('three servers that crash together become one run on the clock of the machine that is shown', () => {
  const out = temp('data')
  const made = build('--sample', '--out', out)
  expect(made.stderr).toBe('')
  expect(made.status).toBe(0)
  expect(readdirSync(out).sort()).toEqual(['one-of-three.json', 'one.json', 'three.json'])
  const run = load(out, 'three')
  expect(run).toMatchObject({ id: 'three', servers: 3, real: false, sample: true, machine: { n: 1, of: 2 }, pause_ms: 1200, silences: [[4000, 5200]], folder: 'site/tests/rounds/sample/cluster-ours/1' })
  expect(run.events.map((e) => [e.step, e.t_ms, e.server])).toEqual([
    ['panic', 4003, 1], ['panic', 4011, 2], ['panic', 4019, 3],
    ['second_linux', 4612, 1], ['second_linux', 4636, 2], ['second_linux', 4660, 3],
    // Server 1 has no machine. The caller of the second machine began 24 ms later than the one that is shown.
    ['machine_runs', 5200, 2], ['machine_runs', 5224, 3],
  ])
  expect(run.events.filter((e) => e.step === 'machine_runs').map((e) => e.machine)).toEqual([1, 2])
  expect(run.console.lines.map(({ text }) => text)).toEqual([
    '[   87.002000] Kernel panic - not syncing: sysrq triggered crash', '[    0.000000] Linux version 7.0.0-sample', '[    0.005554] Kernel command line: elfcorehdr=0x100000000',
  ])
  expect([run.rounds.value, run.went_on.value, run.of.value, run.writes?.kept.value, run.writes?.of.value]).toEqual([1, 4, 4, 5358, 5358])
  // The longest wait of all the machines in all the rounds, and the row that holds it.
  expect(run.longest).toMatchObject({ text: '1.4 s', holds: 'silent for 1.4 s', path: 'site/tests/rounds/sample/cluster-ours/summary.txt' })

  // What these servers need, and what did not crash with them. The sentence stands in the description of the test.
  expect(run.storage).toMatchObject({ text: 'fourth server, with the pool, stays up', path: 'docs/CLUSTER-TEST.md' })

  // The same crash on virtax alone.
  expect(run.plain).toMatchObject({ role: 'control', version: 'vx 0.1.19', servers: 3, folder: 'site/tests/rounds/sample/cluster-plain-old/1' })
  expect(run.plain.events.map((e) => e.step)).toEqual(['panic', 'panic', 'panic'])
  expect(run.plain.samples.at(-1)![0]).toBe(4000)
  expect(run.plain.lost).toMatchObject({ t_ms: 9000, text: 'ConnectionResetError' })
  // What became of a machine is the word of the judges, never the file that was written before they judged.
  expect(run.plain.again).toMatchObject({ text: 'machine_started_again', file: 'rounds.jsonl' })
  expect([run.plain.went_on.value, run.plain.of.value, run.plain.writes?.kept.value, run.plain.writes?.of.value]).toEqual([0, 4, 0, 5358])
})

test('one server that crashes becomes one run, with a round of another form beside it', () => {
  const out = temp('data')
  expect(build('--sample', '--out', out).status).toBe(0)
  const run = load(out, 'one')
  expect(run).toMatchObject({ id: 'one', servers: 1, machine: { n: 1, of: 1 }, pause_ms: 1100, writes: null, storage: null })
  // There were more machines on the server than the one that the judges looked at, and the page has to say so.
  expect(run.on_server).toMatchObject({ value: 3, text: 'the worker is told of 3 machines', file: 'steps.txt', line: 2 })
  expect(run.plain.on_server).toBe(null)
  // The second Linux is seen only when somebody can log in. The first answer says earlier that the machine runs.
  expect(run.events.map((e) => [e.step, e.t_ms])).toEqual([['panic', 3003], ['machine_runs', 4100], ['second_linux', 4200], ['full_server', 4380], ['protected', 6900]])
  expect([run.rounds.value, run.went_on.value, run.of.value]).toEqual([2, 2, 2])
  // The judges have it in ms, and the page has one unit for all.
  expect(run.longest).toMatchObject({ text: '1.3 s', holds: '"silence_ms":1260', path: 'site/tests/rounds/sample/vx/h-2/judged/rounds.jsonl' })
  expect(run.plain).toMatchObject({ role: 'control', servers: 1, answers: 'caller.jsonl', lost: { t_ms: 9000 }, again: { text: '"count":1', file: 'after.jsonl' } })
  expect([run.plain.went_on.value, run.plain.of.value]).toEqual([0, 2])
  expect(run.plain.console.lines.at(-1)!.text).toBe('[    0.000000] Command line: BOOT_IMAGE=/sample')
})

test('the writes of one server are counted as soon as the facts have them for its own rounds', () => {
  const out = temp('data')
  const about = (more: object) => (all: string) => {
    const facts = JSON.parse(all) as Record<string, object>
    const id = 'vx-confirmed-before-on-disk-qemu-sample'
    return JSON.stringify({ ...facts, [id]: { ...facts['vx-went-on-qemu-sample'], value: 1090, n: 1091, unit: 'writes', ...more } }, null, 2)
  }
  const take = (more: object) => {
    const at = copy()
    edit(at, 'facts.json', about(more))
    expect(build('--results', at, '--out', out)).toMatchObject({ status: 0, stderr: '' })
    return load(out, 'one').writes
  }
  const writes = take({})
  // One that was lost is not hidden.
  expect([writes?.kept.value, writes?.of.value]).toEqual([1090, 1091])
  expect(writes?.kept).toMatchObject({ path: 'results/facts.json', unit: 'writes' })
  // The rounds of another program are not these.
  expect(take({ commit: '0123456789'.repeat(4) })).toBe(null)
})

test('of one server of three that crashes the pages get the count and no film', () => {
  const out = temp('data')
  expect(build('--sample', '--out', out)).toMatchObject({ status: 0, stderr: '' })
  const tally = load(out, 'one-of-three') as Tally
  expect(tally).toMatchObject({ id: 'one-of-three', servers: 1, among: 3, real: false, sample: true, folder: 'site/tests/rounds/sample/one-of-three/ours/1' })
  expect(tally).not.toHaveProperty('samples')
  // Only the machines of the server that crashed, and not the ones beside it.
  expect([tally.rounds.value, tally.went_on.value, tally.of.value, tally.writes?.kept.value, tally.writes?.of.value]).toEqual([2, 4, 4, 5360, 5360])
  expect(tally.longest).toMatchObject({ text: '1.6 s', holds: 'silent for 1.6 s', path: 'site/tests/rounds/sample/one-of-three/ours/summary.txt' })
  expect(tally.plain).toMatchObject({ role: 'control', version: 'vx 0.1.19', servers: 1, among: 3, folder: 'site/tests/rounds/sample/one-of-three/plain/1', again: { text: 'machine_started_again', file: 'rounds.jsonl', line: 2 } })
  expect([tally.plain.rounds.value, tally.plain.went_on.value, tally.plain.of.value, tally.plain.writes?.kept.value]).toEqual([1, 0, 2, 0])
})

test('a series that only the table shows may still be on its way, and the build says so', () => {
  const [at, out] = [copy(), temp('data')]
  expect(build('--results', at, '--out', out).stdout).not.toContain('not there yet')
  expect(readdirSync(out)).toContain('one-of-three.json')
  rmSync(join(at, 'one-of-three'), { recursive: true })
  expect(build('--results', at, '--out', out)).toMatchObject({ status: 0, stderr: '', stdout: expect.stringContaining('not there yet: one-of-three (one-of-three/ours/1, one-of-three/plain/1)') })
  expect(readdirSync(out).sort()).toEqual(['one.json', 'three.json'])
})

// Each text and each number that the page can show, with the line that it names.
type Place = { file: string; line: number; to: number; holds: string }
function places(one: Run | Tally): Place[] {
  const counted = ({ path, line, to, value }: Counted) => ({ file: path, line, to, holds: String(value) })
  const { path, line, to, holds } = one.longest
  const shown = isRun(one) ? [one, one.plain].flatMap((round) => [
    ...(round.on_server ? [round.on_server] : []), ...round.events, ...round.console.lines.map((each) => ({ ...each, file: round.console.file })), ...('lost' in round ? [round.lost] : []),
  ].map(({ file, line, text }) => ({ file: `${round.folder}/${file}`, line, to: line, holds: text })).concat(
    round.samples.map(([, count], i) => ({ file: `${round.folder}/${round.answers}`, line: round.sample_lines[i]!, to: round.sample_lines[i]!, holds: `${count}` })),
  )) : []
  const { folder, again } = one.plain
  return [
    ...shown,
    ...[one, one.plain].flatMap(({ rounds, went_on, of, writes }) => [rounds, went_on, of, ...(writes ? [writes.kept, writes.of] : [])]).map(counted)
      // With one server it was counted how often virtax alone lost the machine: each time.
      .map((each) => (each.holds === '0' && each.to > each.line ? { ...each, holds: 'lost' } : each)),
    { file: path, line, to, holds }, { file: `${folder}/${again.file}`, line: again.line, to: again.line, holds: again.text },
    ...(isRun(one) && one.storage ? [{ file: one.storage.path, line: one.storage.line, to: one.storage.line, holds: one.storage.text }] : []),
  ]
}

test('every text and every number of a run stands on the line that it names', () => {
  const out = temp('data')
  expect(build('--sample', '--out', out).status).toBe(0)
  for (const [id, least] of [['three', 100], ['one', 100], ['one-of-three', 11]] as const) {
    const all = places(load(out, id))
    expect(all.length).toBeGreaterThan(least)
    for (const { file, line, to, holds } of all) {
      expect(readFileSync(join(site, '..', file), 'utf8').split('\n').slice(line - 1, to).join('\n'), `${file} line ${line}`).toContain(holds)
    }
  }
})

const talked = (rows: Asked[]): Record<string, string> => ({ 'caller.jsonl': caller(rows), 'guest.jsonl': guest(rows) })

test('a round that cannot be trusted is refused, and nothing is written', () => {
  const out = temp('data')
  const good = build('--results', copy(), '--out', out)
  expect(good.stderr).toBe('')
  expect(good.status).toBe(0)
  expect(load(out, 'three')).toMatchObject({ sample: false, folder: 'results/cluster-ours/1', plain: { sample: false } })
  const before = bytes(out)

  const [three, one, plain, alone_, part_] = ['cluster-ours/1', 'vx/h-1/judged', 'cluster-plain-old/1', 'plain-0.1.19-1', 'one-of-three']
  const rows = count(1200, 4000, 5200, 10_000)
  // Another talk between the caller and the first machine.
  const talk = (change: (rows: Asked[]) => Asked[], dir = `${three}/1-panic`) => (at: string) => put(join(at, dir), talked(change(rows)))
  const lost = count(1200, 4000, Infinity, 10_000)
  const faults: [string, RegExp, (at: string) => void][] = [
    ['no folder', /not there/, (at) => rmSync(join(at, three), { recursive: true })],
    ['a folder in another form', /not a round in a form/, (at) => { rmSync(join(at, one), { recursive: true }) }],
    ['a sample among the recorded ones', /sample/, (at) => edit(at, `${three}/1-panic/meta.json`, (t) => t.replace('"sample":false', '"sample":true'))],
    ['judges that said FAIL', /FAIL/, (at) => edit(at, `${three}/rounds.jsonl`, (t) => t.replace('"verdict":"PASS","reason":"crash_survived"', '"verdict":"FAIL","reason":"crash_survived"'))],
    ['no word of the judges', /0 verdicts/, (at) => edit(at, `${one}/rounds.jsonl`, (t) => t.split('\n')[0]! + '\n')],
    ['a second crash in one round', /2 crashes/, (at) => edit(at, `${one}/rounds.jsonl`, (t) => t.replace('"hits":1', '"hits":2'))],
    ['help by hand', /by hand/, (at) => edit(at, `${one}/rounds.jsonl`, (t) => t.replace('"by_hand":[]', '"by_hand":["restart"]'))],
    ['a console that was not checked', /console_scan/, (at) => edit(at, `${one}/rounds.jsonl`, (t) => t.replace('"console_scan":"checked"', '"console_scan":"not checked"'))],
    ['a machine beside it that was lost', /1 of 2 machines/, (at) => edit(at, `${three}/verdict.json`, (t) => t.replace('"kept": 2', '"kept": 1'))],
    ['a write that is not on the disk', /on the disk/, (at) => edit(at, `${one}/rounds.jsonl`, (t) => t.replace(/"on_disk":\d+/, '"on_disk":7'))],
    ['more writes than answers', /confirmed/, (at) => edit(at, `${one}/rounds.jsonl`, (t) => t.replace(/"confirmed":\d+,"on_disk":\d+/, '"confirmed":99999,"on_disk":99999'))],
    ['a console without the panic', /does not hold the panic/, (at) => edit(at, `${three}/2-panic/console-62.log`, (t) => t.replace('Kernel panic', 'Kernel picnic'))],
    ['a console that ends with the panic', /Linux that came after/, (at) => edit(at, `${one}/1-panic/console-1.log`, (t) => t.split('\n').slice(0, 2).join('\n'))],
    ['a server that comes twice', /not about server 2/, (at) => edit(at, `${three}/crash.jsonl`, (t) => t.replace('"server":2', '"server":3'))],
    ['no word on how many machines the server had', /steps\.txt/, (at) => rmSync(join(at, 'vx/h-1/steps.txt'))],
    ['two starts of one machine', /two starts/, (at) => edit(at, `${three}/1-panic/meta.json`, (t) => t.replace(/"start_ns": \d+/, '"start_ns": 5'))],
    ['a server of an unknown kind', /neither a real nor a virtual/, (at) => edit(at, `${one}/1-panic/meta.json`, (t) => t.replace('"rig": "qemu"', '"rig": "cloud"'))],
    ['a count that never changes', /never changes/, talk((all) => all.map((row) => ({ ...row, count: 7 })))],
    ['a count that goes on with the wrong number', /goes on with/, talk((all) => all.map((row) => (row.t! >= 5200 ? { ...row, count: row.count + 1 } : row)))],
    ['a count that goes back', /count goes back at/, talk((all) => all.map((row) => (row.t === 900 ? { ...row, count: 1 } : row)))],
    ['answers that go back in time', /back in time/, talk((all) => all.map((row) => (row.t === 900 ? { ...row, asked: 700, t: 700 } : row)))],
    ['a silence before the crash', /before the crash/, talk((all) => all.filter(({ t }) => t! <= 2000 || t! >= 2700).map((row) => (row.t === 2700 ? { ...row, asked: 2002 } : row)))],
    ['a silence at the end', /ends in a silence/, talk((all) => all.map(({ t, ...row }) => (t! < 9900 ? { ...row, t } : row)).slice(0, -1))],
    ['no answer at the start', /starts in a silence/, talk((all) => all.slice(7))],
    ['no pause at all', /no pause/, talk((all) => all.map((row, i) => ({ asked: Math.max(0, i * 100 - 98), t: i * 100, count: 1200 + i })))],
    ['an answer to another question', /does not answer/, (at) => edit(at, `${three}/1-panic/guest.jsonl`, (t) => t.replace('"count":1240', '"count":1241'))],
    ['judges that measured another silence', /judges.*1300 ms.*1200 ms/, (at) => edit(at, `${three}/rounds.jsonl`, (t) => t.replace('"silence_ms":1200', '"silence_ms":1300'))],
    ['virtax alone, and the judges say PASS', /0 of 2 machines went on/, (at) => edit(at, `${plain}/rounds.jsonl`, (t) => t.replace('"verdict":"FAIL"', '"verdict":"PASS"'))],
    ['virtax alone, and the count goes on', /must be lost/, (at) => put(join(at, `${plain}/1-panic`), talked(rows))],
    ['virtax alone, and no connection ended', /must be lost/, (at) => edit(at, `${plain}/1-panic/events.jsonl`, (t) => t.replace('ConnectionResetError', 'answered'))],
    ['virtax alone, and it is not the published one', /published/, (at) => edit(at, `${plain}/1-panic/meta.json`, (t) => t.replace('vx 0.1.19,', 'vx 0.1.19+ayw.1,'))],
    ['virtax alone, and the same machine answers again', /must be lost/, (at) => edit(at, `${alone_}/after.jsonl`, (t) => t.replace('sample-boot-2', 'sample-boot-1'))],
    ['virtax alone, and an answer to another question', /another question/, (at) => edit(at, `${alone_}/caller.jsonl`, (t) => t.replace('"answer":{"q":3', '"answer":{"q":4'))],
    // One of three servers, of which there is only the count.
    ['one of three without virtax alone', /not there/, (at) => rmSync(join(at, `${part_}/plain`), { recursive: true })],
    ['one of three, and the machines beside it are counted too', /6 of 6.*4 of 4/, (at) => { for (const name of ['facts.json', `${part_}/ours/summary.txt`]) edit(at, name, (t) => t.replace(/("one-of-three-ours-went-on".*?"value": ?)4(.*?"n": ?)4/s, '$16$26')) }],
    ['one of three, and a machine was lost', /4 of 4.*3 of 4/, (at) => edit(at, `${part_}/ours/summary.txt`, (t) => t.replace('PASS crash_survived', 'FAIL guest_restarted'))],
    ['one of three, and two servers crashed', /2 crashes.*1 server/, (at) => edit(at, `${part_}/ours/1/crash.jsonl`, (t) => t.split('\n')[0]! + '\n' + t)],
    ['one of three beside two of three', /same crash/, (at) => { edit(at, `${part_}/plain/1/crash.jsonl`, (t) => t.split('\n')[0]!.replace('"server":3', '"server":2') + '\n' + t); edit(at, `${part_}/plain/1/servers.jsonl`, (t) => t.replace('"crash":false', '"crash":true')) }],
    ['one of three, and virtax alone kept a machine', /1 went on/, (at) => { for (const name of ['facts.json', `${part_}/plain/summary.txt`]) edit(at, name, (t) => t.replace(/("one-of-three-plain-went-on".*?"value": ?)0/s, '$11').replace('FAIL guest_restarted', 'PASS crash_survived')) }],
    ['one of three, and it is not the published virtax', /published/, (at) => edit(at, `${part_}/plain/1/3-panic/meta.json`, (t) => t.replace('vx 0.1.19,', 'vx 0.1.19+ayw.1,'))],
    ['one of three, and somebody helped by hand', /by hand/, (at) => edit(at, `${part_}/ours/1/rounds.jsonl`, (t) => t.replace('"by_hand":[]', '"by_hand":["restart"]'))],
    // The count over all rounds.
    ['no facts', /facts\.json/, (at) => rmSync(join(at, 'facts.json'))],
    ['a fact that is not there', /cluster-ours-went-on/, (at) => edit(at, 'facts.json', (t) => t.replace('"cluster-ours-went-on"', '"cluster-ours-went"'))],
    ['more machines than there are', /4 of 4.*5 of 5|5 of 5.*4 of 4/, (at) => { for (const name of ['facts.json', 'cluster-ours/summary.txt']) edit(at, name, (t) => t.replace(/("cluster-ours-went-on".*?"value": ?)4(.*?"n": ?)4/s, '$15$25')) }],
    ['a round of the series that was lost', /2 of 2.*1 of 2|1 of 2.*2 of 2/, (at) => edit(at, 'vx/h-2/judged/rounds.jsonl', (t) => t.replace('"verdict":"PASS","reason":"crash_survived"', '"verdict":"FAIL","reason":"crash_survived"'))],
    ['a round of the series that is missing', /2 of 2.*1 of 1|1 of 1.*2 of 2/, (at) => rmSync(join(at, 'vx/h-2'), { recursive: true })],
    ['a count of another program', /commit/, (at) => edit(at, 'facts.json', (t) => t.replace(/("cluster-ours-went-on".*?"commit": ")[0-9a-f]+/s, `$1${'0123456789'.repeat(4)}`))],
    ['a fact about the longest silence that no row has', /1\.1.*1\.4|1\.4.*1\.1/, (at) => { for (const name of ['facts.json', 'cluster-ours/summary.txt']) edit(at, name, (t) => t.replace(/("cluster-ours-silent-s".*?"worst": ?)1\.4/s, '$11.1')) }],
    ['a silence of one server that the facts have in another way', /vx-silence-h-2.*1261.*1260/, (at) => edit(at, 'facts.json', (t) => t.replace(/("vx-silence-h-2".*?"value": ?)1260/s, '$11261'))],
    ['a longest silence that is shorter than the one that is shown', /longest silence/, (at) => {
      for (const name of ['facts.json', 'cluster-ours/summary.txt']) edit(at, name, (t) => t.replace(/("cluster-ours-silent-s".*?"worst": ?)1\.4/s, '$11.1').replace(/silent for 1\.\d s/g, 'silent for 1.1 s'))
    }],
    ['rows without a silence', /no silence/, (at) => edit(at, 'cluster-ours/summary.txt', (t) => t.replace(/silent for/g, 'quiet for'))],
    ['a fact that names a line which is not there', /no such line/, (at) => edit(at, 'facts.json', (t) => t.replace(/"source_line": "results\/cluster-ours\/summary.txt:\d+"/, '"source_line": "results/cluster-ours/summary.txt:4000"'))],
  ]
  expect(lost.at(-1)!.t).toBeUndefined()
  for (const [name, reason, change] of faults) {
    const at = copy()
    change(at)
    const bad = build('--results', at, '--out', out)
    expect.soft(bad.stderr, name).toMatch(reason)
    expect.soft(bad.stderr, name).toMatch(/^refused /)
    expect.soft(bad.status, name).toBe(1)
    expect.soft(bytes(out), name).toEqual(before)
    rmSync(at, { recursive: true })
  }
  console.log(`refusals checked: ${faults.length}`)
})

test('without the sentence about the fourth server three servers are refused', () => {
  const [docs, out] = [temp('docs'), temp('data')]
  const text = readFileSync(join(site, '..', 'docs', 'CLUSTER-TEST.md'), 'utf8')
  writeFileSync(join(docs, 'CLUSTER-TEST.md'), text)
  expect(build('--results', copy(), '--docs', docs, '--out', out)).toMatchObject({ status: 0, stderr: '' })
  const before = bytes(out)
  edit(docs, 'CLUSTER-TEST.md', (all) => all.replace(/^.*fourth server.*stays up.*\n/m, ''))
  expect(build('--results', copy(), '--docs', docs, '--out', out)).toMatchObject({ status: 1, stderr: expect.stringMatching(/^refused .*fourth server/) })
  expect(bytes(out)).toEqual(before)
})

test('two answers in one millisecond, a slow caller and one that rests are taken as they came', () => {
  const cases: [string, (rows: Asked[]) => Asked[]][] = [
    ['two answers in one millisecond', (all) => all.map((row) => (row.t === 900 ? { ...row, asked: 800, t: 800 } : row))],
    ['an answer every 200 ms', (all) => all.filter(({ t }) => (t! / 100) % 2 === 0)],
    ['a caller that asks nothing for 800 ms', (all) => all.filter(({ t }) => t! <= 8000 || t! >= 8900)],
  ]
  for (const [name, change] of cases) {
    const [at, out] = [copy(), temp('data')]
    put(join(at, 'cluster-ours/1/1-panic'), talked(change(count(1200, 4000, 5200, 10_000))))
    expect(build('--results', at, '--out', out).stderr, name).toBe('')
    expect(load(out, 'three').silences, name).toEqual([[4000, 5200]])
  }
  // A machine that is slow once more after it came back. The judges let it pass, and the page shows it.
  const [at, out] = [copy(), temp('data')]
  put(join(at, 'cluster-ours/1/1-panic'), talked(count(1200, 4000, 5200, 10_000).filter(({ t }) => t! <= 5200 || t! >= 5900).map((row) => (row.t === 5900 ? { asked: 5202, t: 5900, count: 0 } : row))
    .map((row, i, all) => (row.count === 0 ? { ...row, count: all[i - 1]!.count + 1 } : row))))
  expect(build('--results', at, '--out', out).stderr).toBe('')
  expect(load(out, 'three')).toMatchObject({ silences: [[4000, 5200], [5200, 5900]], pause_ms: 1200 })
})

// The rounds of this repository, as they are. Each link that the page makes of them leads to a line that git holds.
test('the recorded rounds of this repository are taken', () => {
  const repo = join(site, '..')
  const results = join(repo, 'results')
  const there = Object.entries(rounds).filter(([, { ours }]) => existsSync(join(results, ours)))
  expect(there.length).toBeGreaterThan(0)
  const [named, out] = [join(temp('named'), 'rounds.json'), temp('data')]
  writeFileSync(named, JSON.stringify(Object.fromEntries(there)))
  const made = build('--rounds', named, '--out', out)
  expect(made.stderr).toBe('')
  const git = (...args: string[]) => spawnSync('git', args, { cwd: repo, encoding: 'utf8', maxBuffer: 1 << 26 })
  const held = new Map<string, string[]>()
  for (const [id] of there) {
    const run = load(out, id)
    expect(run.sample).toBe(false)
    expect(run.went_on.value).toBe(run.of.value)
    expect(run.plain.went_on.value).toBe(0)
    for (const { file, line, to, holds } of places(run)) {
      const kept = [run, run.plain, run.went_on, run.of, run.plain.went_on, run.plain.of, run.writes?.kept, run.plain.writes?.kept, run.longest, ...(isRun(run) ? [run.storage] : [])]
        .find((one) => one && ('path' in one ? one.path === file : file.startsWith(`${one.folder}/`)))!.kept
      const at = `${kept}:${file}`
      if (!held.has(at)) held.set(at, git('show', at).stdout.split('\n'))
      expect(held.get(at)!.slice(line - 1, to).join('\n'), `${file} line ${line}`).toContain(holds)
    }
  }

  // What git does not hold has no link.
  const extra = join(results, 'not-committed')
  mkdirSync(extra)
  writeFileSync(join(extra, 'meta.json'), '{}')
  try {
    expect(keptIn(repo)(extra)).toBe(null)
  } finally {
    rmSync(extra, { recursive: true })
  }
})

test('without a round nothing is built, and a sample is never taken for a recorded one', () => {
  const out = temp('data')
  expect(build('--results', temp('results'), '--out', out)).toMatchObject({ status: 1, stderr: expect.stringMatching(/^refused .*not there/) })
  expect(build('--results', sample, '--out', out)).toMatchObject({ status: 1, stderr: expect.stringMatching(/sample/) })
  expect(readdirSync(out)).toEqual([])
  // The makers of the sample are the ones that the tests above change.
  expect([cluster(true), cluster(false), single(1), alone()].every((made) => Object.keys(made).length > 3)).toBe(true)
})
