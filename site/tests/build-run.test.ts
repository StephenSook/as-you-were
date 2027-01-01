import { spawnSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { cpSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { expect, test } from '@playwright/test'
import { type Control, type Counted, type Loads, isRun, isSession, isWatched, type Long, type Run, type Series, type Session, type Tally } from '../src/data/run.ts'
import { lineOf } from '../src/data/link.ts'
import { keptIn } from '../scripts/build-run.ts'
import { alone, type Asked, caller, cluster, count, guest, jobs, makeSample, put, rented, session, single } from './rounds/make-sample.ts'

const site = join(import.meta.dirname, '..')
const sample = join(site, 'tests', 'rounds', 'sample')
type Named = Record<string, { ours: string; plain?: string; like?: string }>
const rounds = JSON.parse(readFileSync(join(site, 'rounds.json'), 'utf8')) as Named
// The sample has folders of its own, so that a change in rounds.json does not touch it.
const samples = join(site, 'tests', 'rounds', 'rounds.json')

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
  // A recording of a real server needs the parts of its silence too. Keep this invented table in the copy.
  const facts = JSON.parse(readFileSync(join(results, 'facts.json'), 'utf8')) as Record<string, { value: number; commit: string }>
  const { value: pause, commit } = facts['rented-silence-r-1']!
  const parts = ['stop', 'linux', 'told', 'drives', 'storage', 'network', 'goes', 'answer']
  const share = Math.floor(pause / parts.length)
  const rows = parts.map((step) => {
    const value = step === 'answer' ? pause - share * (parts.length - 1) : share
    const range = step === 'stop' || step === 'answer'
    return { id: `rented-r-1-within-${step}`, unit: `ms until ${step}`, value: range ? value - 1 : value, worst: range ? value + 1 : null, commit, n: 1 }
  })
  writeFileSync(join(results, 'rented/two-seconds.txt'), [
    'ms  r-1',
    ...rows.map(({ unit, value, worst }) => `${unit.slice(3)}  ${value}${worst ? ` to ${worst}` : ''}`),
    `together, the silence that the judges found  ${pause}`, '',
    ...rows.map((row) => `FACT ${JSON.stringify(row)}`),
  ].join('\n'))
  // The long series has no such table. There the first round has the steps as its server wrote them down.
  const [boot, id] = ['36f214b8-invented', 'mch_invented']
  writeFileSync(join(results, 'loads/q-1/kept.txt'), [
    `{"boot":"${boot}","after_ms":700}`, '== /run/raise/steps.txt', '   900 ms the worker is told of 1 machines', "  1100 ms the server's own drives are there",
    '  1200 ms the storage server is started', '  1700 ms the network is there', '  1790 ms machine mch_another goes on', `  1800 ms machine ${id} goes on`, '', '== /run/raise/net.txt', '',
  ].join('\n'))
  const meta = 'loads/q-1/judged/1-panic/meta.json'
  writeFileSync(join(results, meta), JSON.stringify({ ...(JSON.parse(readFileSync(join(results, meta), 'utf8')) as object), server_boot_before: boot, after: { id } }))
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
  // An entry with `like` is one of these crashes once more, with another build. There may be any number of them.
  const own = (named: Named) => Object.keys(named).filter((id) => !named[id]!.like)
  expect(own(rounds)).toEqual(['real-hundred', 'three', 'real', 'one', 'one-of-three', 'public', 'session', 'kubernetes'])
  for (const { like } of Object.values(rounds)) if (like) expect(['three', 'real', 'one-of-three']).toContain(like)
  // What a page can show of the recorded rounds is also in the sample, on which most tests run.
  const sampled = JSON.parse(readFileSync(samples, 'utf8')) as Named
  expect(own(sampled).sort()).toEqual(own(rounds).sort())
  // The first page begins with the first run of its list: here with a real server, and in the sample with virtual ones. So both are tested.
  expect([rounds, sampled].map((named) => own(named)[0])).toEqual(['real-hundred', 'three'])
  expect(sampled['three-next']!.like).toBe('three')
  const named = Object.values(rounds).flatMap(({ ours, plain }) => (plain ? [ours, plain] : [ours]))
  for (const name of files(join(site, 'src')).map((file) => join('src', file)).concat('vite.config.ts', 'scripts/rounds.ts')) {
    for (const folder of named) expect(readFileSync(join(site, name), 'utf8'), `${name} does not name ${folder}`).not.toContain(folder)
  }
})

test('three servers that crash together become one run on the clock of the machine that is shown', () => {
  const out = temp('data')
  const made = build('--sample', '--out', out)
  expect(made.stderr).toBe('')
  expect(made.status).toBe(0)
  expect(readdirSync(out).sort()).toEqual(['kubernetes.json', 'one-of-three.json', 'one.json', 'public.json', 'real-hundred.json', 'real.json', 'session.json', 'three-next.json', 'three.json'])
  const run = load(out, 'three')
  expect(run).toMatchObject({ id: 'three', servers: 3, real: false, sample: true, machine: { n: 1, of: 2 }, pause_ms: 1200, silences: [[4000, 5200]], then_ms: null, folder: 'site/tests/rounds/sample/cluster-ours/1' })
  expect(run.events.map((e) => [e.step, e.t_ms, e.server])).toEqual([
    ['panic', 4003, 1], ['panic', 4011, 2], ['panic', 4019, 3],
    ['second_linux', 4612, 1], ['second_linux', 4636, 2], ['second_linux', 4660, 3],
    // Server 1 has no machine. The caller of the second machine began 24 ms later than the one that is shown.
    ['machine_runs', 5200, 2], ['machine_runs', 5224, 3],
    // What came back on server 1 is virtax itself, and times.json says when that was seen.
    ['virtax_runs', 6100, 1],
  ])
  expect(run.events.at(-1)).toMatchObject({ text: '"server":1,"unit_ns":5006100000000', file: 'times.json', line: 1, kind: 'recorded' })
  expect(run.events.filter((e) => e.step === 'machine_runs').map((e) => e.machine)).toEqual([1, 2])
  expect(run.console.lines.map(({ text }) => text)).toEqual([
    '[   87.002000] Kernel panic - not syncing: sysrq triggered crash', '[    0.000000] Linux version 7.0.0-sample', '[    0.005554] Kernel command line: elfcorehdr=0x100000000',
  ])
  expect([run.rounds.value, run.went_on.value, run.of.value, run.writes?.kept.value, run.writes?.of.value]).toEqual([1, 4, 4, 5358, 5358])
  // The longest wait of all the machines in all the rounds, and the row that holds it.
  expect(run.longest).toMatchObject({ text: 'about 1.4 s', holds: 'silent for 1.4 s', path: 'site/tests/rounds/sample/cluster-ours/summary.txt' })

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
  // The judges have it in ms, and so has the page: rounded it would say less than is true.
  expect(run.longest).toMatchObject({ text: '1,260 ms', holds: '"silence_ms":1260', path: 'site/tests/rounds/sample/vx/h-2/judged/rounds.jsonl' })
  expect(run.plain).toMatchObject({ role: 'control', servers: 1, answers: 'caller.jsonl', lost: { t_ms: 9000 }, again: { text: '"count":1', file: 'after.jsonl' } })
  // Its files have the time of the order to crash, and those of the others the time at which the line of the panic was seen.
  expect(run.plain.events).toMatchObject([{ step: 'panic', t_ms: 2900, ordered: true }])
  for (const other of [run, load(out, 'real'), load(out, 'real').plain, load(out, 'three'), load(out, 'three').plain]) for (const e of other.events) expect(e).not.toHaveProperty('ordered')
  expect([run.plain.went_on.value, run.plain.of.value]).toEqual([0, 2])
  expect(run.plain.console.lines.at(-1)!.text).toBe('[    0.000000] Command line: BOOT_IMAGE=/sample')
})

test('one real server becomes a run of its own, beside virtax alone on the same server', () => {
  const out = temp('data')
  expect(build('--sample', '--out', out)).toMatchObject({ status: 0, stderr: '' })
  const run = load(out, 'real')
  expect(run).not.toHaveProperty('recovery')
  expect(run).toMatchObject({ id: 'real', servers: 1, real: true, machine: { n: 1, of: 1 }, pause_ms: 2100, storage: null, folder: 'site/tests/rounds/sample/rented/r-1' })
  // This form of a round keeps the steps of its comeback in another file.
  expect(run.on_server).toMatchObject({ value: 1, text: 'the worker is told of 1 machines', file: 'kept.txt', line: 2 })
  // Where the caller was is in the description of the series, and nowhere in the files of a round.
  expect(run.caller).toMatchObject({ text: 'in the same data centre', path: 'site/tests/rounds/sample/rented/README.md', line: 7 })
  // No plan says of the sample that the same caller measured virtax alone, so the page does not say it.
  expect(run.plain.same).toBe(null)
  expect(run.events.map((e) => [e.step, e.t_ms, e.server])).toEqual([['panic', 3004, 1], ['machine_runs', 5100, 1], ['second_linux', 12_600, 1]])
  expect([run.rounds.value, run.went_on.value, run.of.value, run.writes?.kept.value, run.writes?.of.value]).toEqual([2, 2, 2, 2180, 2180])
  expect(run.longest).toMatchObject({ text: '2,300 ms', path: 'site/tests/rounds/sample/rented/r-2/judged/rounds.jsonl' })

  // Virtax alone. The connection did not break: nobody answered on it any more, until another start of the machine answered on a new one.
  expect(run.plain).toMatchObject({
    role: 'control', version: 'vx 0.1.19', servers: 1, real: true, folder: 'site/tests/rounds/sample/rented-controls/c-makers',
    lost: { t_ms: 72_000, text: 'new_start', broke: false }, again: { text: 'guest_restarted', file: 'judged/rounds.jsonl', line: 1 },
  })
  expect(run.plain.events.map((e) => e.step)).toEqual(['panic'])
  // Its folder has no number at the end, so it is a series of its own. The two setups of ours beside it are not counted with it.
  expect([run.plain.rounds.value, run.plain.went_on.value, run.plain.of.value, run.plain.writes?.kept.value, run.plain.writes?.of.value]).toEqual([1, 0, 1, 0, 1290])
  // The connections that did break say so.
  expect(load(out, 'three').plain.lost.broke).toBe(true)
  expect(load(out, 'one').plain.lost.broke).toBe(true)
})

test('an open transaction becomes two texts, each line as its file has it', () => {
  const out = temp('data')
  expect(build('--sample', '--out', out)).toMatchObject({ status: 0, stderr: '' })
  const talk = load(out, 'session') as unknown as Session
  const file = '1-panic-clients/psql.txt'
  expect(talk).toMatchObject({ id: 'session', folder: 'site/tests/rounds/sample/stock/1-ours', file, version: 'vx 0.1.19+sample', real: false, names: ['41', '700'], went_on: { value: 2 }, of: { value: 2 } })
  expect(talk.plain).toMatchObject({ folder: 'site/tests/rounds/sample/stock/1-plain', file, version: 'vx 0.1.19', real: false, names: ['40', '700'], went_on: { value: 0 }, of: { value: 2 } })
  const asks = 'postgres=# SELECT pg_backend_pid(), pg_current_xact_id(), pg_postmaster_start_time(), clock_timestamp();'
  // The beginning, the last answer before the panic, the panic, the next question and what came of it, and the end.
  expect(talk.lines.map(({ part, t, text }) => [part, t, text.replace(/ +/g, ' ').trim()])).toEqual([
    ['begin', '0.000', 'postgres=# BEGIN;'], ['begin', '0.000', 'BEGIN'],
    ['before', '1.102', asks], ['before', '1.103', '41 | 700 | 2026-12-23 00:00:01.234567+00 | 2026-12-23 00:00:03.103000+00'],
    ['panic', '1.312', '---- its console: [ 21.000000] Kernel panic - not syncing: sysrq triggered crash'],
    ['after', '1.352', asks], ['after', '3.861', '41 | 700 | 2026-12-23 00:00:01.234567+00 | 2026-12-23 00:00:05.861000+00'],
    ['end', '4.310', 'postgres=# COMMIT;'], ['end', '4.316', 'COMMIT'],
  ])
  expect(talk.plain.lines.map(({ part, t, text }) => [part, t, text.replace(/ +/g, ' ').trim()]).slice(4)).toEqual([
    ['panic', '1.244', '---- its console: [ 21.000000] Kernel panic - not syncing: sysrq triggered crash'],
    ['after', '1.352', asks], ['after', '8.102', '(ConnectionError: psql has ended)'],
  ])
  // Word for word.
  for (const side of [talk, talk.plain]) {
    const raw = readFileSync(join(site, '..', side.folder, side.file), 'utf8').split('\n')
    for (const { line, t, text } of side.lines) expect(raw[line - 1]).toBe(`${t.padStart(9)}  ${text}`)
  }
})

test('jobs on public computers become a count: a lost one is in it, and one without a verdict is not', () => {
  const out = temp('data')
  expect(build('--sample', '--out', out)).toMatchObject({ status: 0, stderr: '' })
  const all = load(out, 'public') as unknown as Tally
  const [folder, path] = ['site/tests/rounds/sample/jobs', 'site/tests/rounds/sample/jobs/all-rounds.txt']
  expect(all).toMatchObject({
    id: 'public', folder, version: 'vx 0.1.19+sample.2', servers: 1, real: false, went_on: { value: 2, path }, of: { value: 3, path }, rounds: { value: 3 },
    // Nobody measured a wait there, and nobody counted writes.
    longest: null, writes: null,
    plain: { role: 'control', folder: `${folder}-plain`, version: 'vx 0.1.20', went_on: { value: 0 }, of: { value: 2 }, again: { file: 'counted.txt', line: 5 } },
    jobs: {
      place: { text: 'public computers of GitHub', path }, lost: [{ text: 'connection broken off, value kept', path, line: 7, after: '4.1', alive: true }], cause: { path: `${folder}/README.md` },
      unjudged: { value: 3, path, why: [{ text: 'no answer at all', line: 9, times: 2 }, { text: 'no answer shortly before the crash', line: 8, times: 1 }] },
    },
  })
  // Without virtax alone beside them they are no other jobs.
  const [at, list] = [copy(), join(temp('rounds'), 'rounds.json')]
  writeFileSync(list, readFileSync(samples, 'utf8').replace(' "plain": "jobs-plain",', ''))
  expect(build('--results', at, '--rounds', list, '--out', out)).toMatchObject({ status: 0, stderr: '' })
  expect(load(out, 'public')).toMatchObject({ plain: null, went_on: { value: 2 }, of: { value: 3 } })
})

test('the same crash with another build is counted by itself, and only from the summary of its rounds', () => {
  const out = temp('data')
  expect(build('--sample', '--out', out)).toMatchObject({ status: 0, stderr: '' })
  const next = load(out, 'three-next') as unknown as Tally
  expect(next).toMatchObject({
    id: 'three-next', folder: 'site/tests/rounds/sample/next/all', version: 'vx 0.1.19+sample.4', servers: 3, real: false, plain: null,
    rounds: { value: 2 }, went_on: { value: 4 }, of: { value: 4 }, writes: { kept: { value: 5350 }, of: { value: 5350 } }, longest: { text: 'about 3.1 s' },
  })
  expect(next).not.toHaveProperty('samples')
})

test('the one server crashed once more with another build: the longest wait of all its callers', () => {
  const [at, out, list] = [copy(), temp('data'), join(temp('rounds'), 'rounds.json')]
  const named = JSON.parse(readFileSync(samples, 'utf8')) as Named
  const again = (like: string) => writeFileSync(list, JSON.stringify({ 'real-next': { ours: 'rented/r-1', like }, ...named }))
  const made = () => build('--results', at, '--rounds', list, '--out', out)
  again('real')
  expect(made()).toMatchObject({ status: 0, stderr: '' })
  const next = load(out, 'real-next') as unknown as Tally
  expect(next).toMatchObject({ like: 'real', servers: 1, real: true, went_on: { value: 2 }, of: { value: 2 }, longest: { text: '2,300 ms' }, plain: null })
  expect(load(out, 'real').third).toBe(null)
  expect(next).not.toHaveProperty('samples')
  // A second caller waited longer. Its machine is not counted, and its wait is in a list of the series.
  writeFileSync(join(at, 'rented/longest-wait.txt'), 'The longest wait, ms\n\nround     the judged machine   the third machine\nr-1                    2,100               3,418\nr-2                    2,300               3,447\n')
  const third = (value: number) => edit(at, 'facts.json', (text) => {
    const facts = JSON.parse(text) as Record<string, object>
    return JSON.stringify({ ...facts, 'rented-longest-wait-third': { ...facts['rented-silence-r-1'], value, n: 2, worst: 3418, source_line: 'results/rented/longest-wait.txt:5' } }, null, 2)
  })
  third(3447)
  expect(made()).toMatchObject({ status: 0, stderr: '' })
  for (const id of ['real', 'real-next']) expect(load(out, id)).toMatchObject({ longest: { text: '3,447 ms', holds: '3,447', path: 'results/rented/longest-wait.txt', line: 5, round: 'r-2' }, went_on: { value: 2 } })
  // The run that is shown is the first round, and its page says what that caller waited in it.
  expect(load(out, 'real').third).toMatchObject({ text: '3,418 ms', line: 4, round: 'r-1' })
  third(3446)
  expect(made()).toMatchObject({ status: 1, stderr: expect.stringMatching(/rented-longest-wait-third says 3446 of 2, .* 3447 of 2/) })
  third(3447)
  again('one')
  expect(made()).toMatchObject({ status: 1, stderr: expect.stringMatching(/not the same crash/) })
})

test('for another series it is enough to name its folders in rounds.json', () => {
  const [at, out, list] = [copy(), temp('data'), join(temp('rounds'), 'rounds.json')]
  // The same rounds once more, as the next series of this server: other folders, and other names of the facts.
  for (const name of ['rented', 'rented-controls']) cpSync(join(at, name), join(at, `${name}-7`), { recursive: true })
  const facts = JSON.parse(readFileSync(join(at, 'facts.json'), 'utf8')) as Record<string, { source_line: string }>
  const next = (text: string) => text.replace(/\brented(-controls)?(?=[-/])/, 'rented$1-7')
  edit(at, 'rented-7/two-seconds.txt', (text) => text.split('\n').map(next).join('\n'))
  const more = Object.entries(facts).filter(([id]) => id.startsWith('rented')).map(([id, fact]) => [next(id), { ...fact, source_line: next(fact.source_line) }])
  writeFileSync(join(at, 'facts.json'), JSON.stringify({ ...facts, ...Object.fromEntries(more) }, null, 2) + '\n')
  const named = JSON.parse(readFileSync(samples, 'utf8')) as Named
  writeFileSync(list, JSON.stringify({ ...named, real: { ours: 'rented-7/r-1', plain: 'rented-controls-7/c-makers' } }))
  expect(build('--results', at, '--rounds', list, '--out', out)).toMatchObject({ status: 0, stderr: '' })
  expect(load(out, 'real')).toMatchObject({ folder: 'results/rented-7/r-1', went_on: { value: 2, path: 'results/rented-7/again.txt' }, plain: { folder: 'results/rented-controls-7/c-makers' } })
})

test('a series that does not say where its caller was gets no word about it, and the build tells of that', () => {
  const [at, out] = [copy(), temp('data')]
  edit(at, 'rented/README.md', (text) => text.replace('The caller was in the same data centre.', ''))
  const made = build('--results', at, '--rounds', samples, '--out', out)
  expect(made).toMatchObject({ status: 0, stderr: '' })
  expect(made.stdout).toContain('rented/README.md does not say where the caller was')
  expect(load(out, 'real').caller).toBe(null)
  expect(build('--sample', '--out', out).stdout).not.toContain('does not say where')
})

test('how long a new connection waited on virtax alone is taken from every round of it, or not at all', () => {
  const [at, out] = [copy(), temp('data')]
  const rows = 'rented-controls/c-makers/judged/rounds.jsonl'
  const anew = () => {
    expect(build('--results', at, '--rounds', samples, '--out', out)).toMatchObject({ status: 0, stderr: '' })
    return load(out, 'real').plain.anew
  }
  // The sample has rows from before the judges measured it.
  expect(anew()).toBe(null)
  edit(at, rows, (text) => text.replace('"silence_ms":69000', '"new_connection_ms":68384,$&'))
  const wait = { ms: 68_384, text: '68,384 ms', holds: '"new_connection_ms":68384', path: `results/${rows}`, line: 1 }
  expect(anew()).toMatchObject({ least: wait, most: wait })
  // Without the word of the judges that the old connection was lost there is nothing to say.
  edit(at, rows, (text) => text.replace('"connection_reset",', ''))
  expect(anew()).toBe(null)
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
    expect(build('--results', at, '--rounds', samples, '--out', out)).toMatchObject({ status: 0, stderr: '' })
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
  expect(tally.longest).toMatchObject({ text: 'about 1.6 s', holds: 'silent for 1.6 s', path: 'site/tests/rounds/sample/one-of-three/ours/summary.txt' })
  expect(tally.plain).toMatchObject({ role: 'control', version: 'vx 0.1.19', servers: 1, among: 3, folder: 'site/tests/rounds/sample/one-of-three/plain/1', again: { text: 'machine_started_again', file: 'rounds.jsonl', line: 2 } })
  expect([tally.plain!.rounds.value, tally.plain!.went_on.value, tally.plain!.of.value, tally.plain!.writes?.kept.value]).toEqual([1, 0, 2, 0])
})

test('a long series under several loads has its own count, each load by itself, and the wait of every crash', () => {
  const out = temp('data')
  expect(build('--sample', '--out', out)).toMatchObject({ status: 0, stderr: '' })
  const long = load(out, 'real-hundred') as unknown as Tally
  const path = 'site/tests/rounds/sample/loads/counted.txt'
  expect(long).toMatchObject({
    servers: 1, real: true, plain: { folder: 'site/tests/rounds/sample/rented-controls/c-makers', went_on: { value: 0 } }, rounds: { value: 4, path }, went_on: { value: 4, path }, of: { value: 4, path }, writes: { kept: { value: 4360 }, of: { value: 4360 } }, longest: { text: '3,200 ms' },
    loads: {
      each: [
        { name: 'idle', words: { text: 'nothing beside it' }, went_on: { value: 2 }, of: { value: 2 }, waits: [['q-1', 2000], ['q-4', 1900]] },
        { name: 'net', words: { text: 'one connection between two more machines' }, went_on: { value: 2 }, of: { value: 2 }, waits: [['q-2', 2400], ['q-3', 3200]] },
      ],
      shortest: { value: 1900 }, longest: { value: 3200 }, over: { value: 1 }, least: { value: 39.8 }, sure: { text: 'with 95% confidence' },
    },
  })
  // Its first round has a film. As one more build of another crash the series has only its count.
  expect(long).toMatchObject({ folder: 'site/tests/rounds/sample/loads/q-1', pause_ms: 2000 })
  expect(long).not.toHaveProperty('open')
  const list = join(temp('rounds'), 'rounds.json')
  const named = JSON.parse(readFileSync(samples, 'utf8')) as Named
  writeFileSync(list, JSON.stringify({ ...named, 'real-hundred': { ours: named['real-hundred']!.ours, like: 'real', loads: true } }))
  expect(build('--sample', '--rounds', list, '--out', out)).toMatchObject({ status: 0, stderr: '' })
  expect(load(out, 'real-hundred')).toMatchObject({ like: 'real', plain: null, loads: (long as unknown as Long).loads })
  expect(load(out, 'real-hundred')).not.toHaveProperty('samples')
})

test('without a table of its silence a real server has the steps of the round itself, and what nobody timed is given as a range', () => {
  const [at, out] = [copy(), temp('data')]
  const made = () => build('--results', at, '--rounds', samples, '--out', out)
  expect(made()).toMatchObject({ status: 0, stderr: '' })
  const { recovery, silences: [[from, to]] } = load(out, 'real-hundred') as Run & { silences: [[number, number]] }
  expect(recovery!.map(({ step, min_ms, max_ms }) => [step, min_ms, max_ms])).toEqual([
    ['stop', 0, 200], ['linux', 700, 700], ['told', 200, 200], ['drives', 200, 200], ['storage', 100, 100], ['network', 500, 500], ['goes', 100, 100], ['answer', 0, 200],
  ])
  expect(recovery!.map(({ end_ms }) => end_ms - from)).toEqual([100, 800, 1000, 1200, 1300, 1800, 1900, to - from])
  const kept = 'loads/q-1/kept.txt'
  for (const [why, change] of [
    [/0 lines like .*drives/, (t) => t.replace(/.*drives.*\n/, '')],
    [/2 lines like .*network/, (t) => t.replace(/.*network is there\n/, '$&$&')],
    [/0 lines like .*after_ms/, (t) => t.replace('36f214b8', '00000000')],
    [/0 lines like/, (t) => t.replace('mch_invented', 'mch_other')],
    [/not in their order: 700, 900, 1100, 1200, 1700, 1600 ms/, (t) => t.replace('  1800 ms', '  1600 ms')],
    [/went on 2800 ms after the stop.* 2000 ms/, (t) => t.replace('  1800 ms', '  2800 ms')],
  ] as [RegExp, (text: string) => string][]) {
    const was = readFileSync(join(at, kept), 'utf8')
    edit(at, kept, change)
    expect(made()).toMatchObject({ status: 1, stderr: expect.stringMatching(why) })
    writeFileSync(join(at, kept), was)
  }
})

test('a series whose large files are packed is read as the one that is not, and nothing of it stays on the computer', () => {
  const [at, open, out, room] = [copy(), temp('data'), temp('data'), temp('room')]
  const made = (to: string) => spawnSync(process.execPath, [join(site, 'scripts', 'build-run.ts'), '--results', at, '--rounds', samples, '--out', to], { encoding: 'utf8', cwd: site, env: { ...process.env, TMPDIR: room } })
  expect(made(open)).toMatchObject({ status: 0, stderr: '' })
  const answers = readFileSync(join(at, 'loads/q-1/judged/1-panic/guest.jsonl'))
  // The program is the one of the recorded series.
  cpSync(join(site, '..', 'results', 'rented-4', 'raw.py'), join(at, 'loads', 'raw.py'))
  expect(spawnSync('python3', ['-I', join(at, 'loads', 'raw.py'), 'pack', join(at, 'loads')], { encoding: 'utf8' })).toMatchObject({ status: 0, stderr: '' })
  expect(files(join(at, 'loads', 'q-1')).filter((name) => /raw|caller|guest/.test(name))).toEqual(['raw.tar.xz'])
  // The answers of the film are links, and none leads into an archive. So they have to lie open too, as they are in it.
  expect(made(out)).toMatchObject({ status: 1, stderr: expect.stringMatching(/^refused loads\/q-1: judged\/1-panic\/guest\.jsonl is packed, and loads\/open\/q-1 does not have it/m) })
  const lies = join(at, 'loads/open/q-1/guest.jsonl')
  mkdirSync(dirname(lies), { recursive: true })
  writeFileSync(lies, answers.subarray(0, -1))
  expect(made(out)).toMatchObject({ status: 1, stderr: expect.stringMatching(/loads\/open\/q-1\/guest\.jsonl is not the one in the archive of loads\/q-1$/m) })
  writeFileSync(lies, answers)
  expect(made(out)).toMatchObject({ status: 0, stderr: '' })
  const { open: found, ...rest } = load(out, 'real-hundred')
  expect(found).toMatchObject({ folder: 'results/loads/open/q-1' })
  expect(rest).toEqual(load(open, 'real-hundred'))
  writeFileSync(join(out, 'real-hundred.json'), readFileSync(join(open, 'real-hundred.json')))
  expect(bytes(out)).toEqual(bytes(open))
  // An archive that is not the one of the list is refused, also when it can be opened.
  cpSync(join(at, 'loads/q-1/raw.tar.xz'), join(at, 'loads/q-2/raw.tar.xz'))
  expect(made(out)).toMatchObject({ status: 1, stderr: expect.stringMatching(/^refused loads\/q-1: raw\.py cannot unpack it: q-2\/raw\.tar\.xz is not the file that raw\.txt names$/m) })
  expect(bytes(out)).toEqual(bytes(open))
  expect(readdirSync(room)).toEqual([])
})

// Each text and each number that the page can show, with the line that it names.
type Place = { file: string; line: number; to: number; holds: string }
const inLoads = ({ each, shortest, longest, over, same, least, sure, plan }: Loads): { counted: Counted[]; said: { path: string; line: number; kept: string; text: string }[] } =>
  ({ counted: [...each.flatMap(({ went_on, of }) => [went_on, of]), shortest, longest, over, least], said: [...each.map(({ words }) => words), same, sure, plan] })
// Where the page's own link to a file of a round leads.
const lies = (round: Run | Control, file: string): string => /^\/blob\/[^/]+\/(.*)#L1$/.exec(lineOf('', round, file, 1))![1]!
function places(one: Series): Place[] {
  const counted = ({ path, line, to, value }: Counted) => ({ file: path, line, to, holds: String(value) })
  if (isSession(one)) {
    return [one, one.plain].flatMap((side) => [...side.lines.map(({ line, text }) => ({ file: `${side.folder}/${side.file}`, line, to: line, holds: text })), counted(side.went_on), counted(side.of)])
  }
  if (isWatched(one)) return [one, one.plain].flatMap(({ went_on, of, unchanged }) => [went_on, of, unchanged].map(counted))
  if ('jobs' in one) {
    const { place, lost, cause, unjudged } = one.jobs!
    return [
      ...[one.rounds, one.went_on, one.of, unjudged, ...(one.plain ? [one.plain.of] : [])].map(counted), ...lost.map(({ path, line, after }) => ({ file: path, line, to: line, holds: `| ${after}` })),
      ...[place, ...lost, ...(cause ? [cause] : []), ...unjudged.why].map(({ path, line, text }) => ({ file: path, line, to: line, holds: text })),
      ...(one.plain ? [{ file: `${one.plain.folder}/${one.plain.again.file}`, line: one.plain.again.line, to: one.plain.again.line, holds: one.plain.again.text }] : []),
    ]
  }
  const { path, line, to, holds } = one.longest!
  const loads = 'loads' in one ? inLoads(one.loads!) : { counted: [], said: [] }
  const shown = isRun(one) ? [one, one.plain].flatMap((round) => [
    ...(round.on_server ? [round.on_server] : []), ...round.events, ...round.console.lines.map((each) => ({ ...each, file: round.console.file })), ...('lost' in round ? [round.lost] : []),
  ].map(({ file, line, text }) => ({ file: lies(round, file), line, to: line, holds: text })).concat(
    round.samples.map(([, count], i) => ({ file: lies(round, round.answers), line: round.sample_lines[i]!, to: round.sample_lines[i]!, holds: `${count}` })),
  )) : []
  return [
    ...shown, ...loads.counted.map(counted), ...loads.said.map(({ path, line, text }) => ({ file: path, line, to: line, holds: text })),
    ...[one, ...(one.plain ? [one.plain] : [])].flatMap(({ rounds, went_on, of, writes }) => [rounds, went_on, of, ...(writes ? [writes.kept, writes.of] : [])]).map(counted)
      // With one server it was counted how often virtax alone lost the machine: each time.
      .map((each) => (each.holds === '0' && each.to > each.line ? { ...each, holds: 'lost' } : each)),
    { file: path, line, to, holds }, ...(one.plain ? [one.plain] : []).map(({ folder, again }) => ({ file: `${folder}/${again.file}`, line: again.line, to: again.line, holds: again.text })),
    ...(isRun(one) && one.third ? [{ file: one.third.path, line: one.third.line, to: one.third.to, holds: one.third.holds }] : []),
    ...(isRun(one) ? [one.storage, one.caller] : []).flatMap((said) => (said ? [{ file: said.path, line: said.line, to: said.line, holds: said.text }] : [])),
  ]
}

test('every text and every number of a run stands on the line that it names', () => {
  const out = temp('data')
  expect(build('--sample', '--out', out).status).toBe(0)
  for (const [id, least] of [['three', 100], ['real', 100], ['one', 100], ['one-of-three', 11], ['public', 10], ['three-next', 5], ['real-hundred', 18], ['session', 19]] as const) {
    const all = places(load(out, id))
    expect(all.length).toBeGreaterThan(least)
    for (const { file, line, to, holds } of all) {
      expect(readFileSync(join(site, '..', file), 'utf8').split('\n').slice(line - 1, to).join('\n'), `${file} line ${line}`).toContain(holds)
    }
  }
})

const talked = (rows: Asked[]): Record<string, string> => ({ 'caller.jsonl': caller(rows), 'guest.jsonl': guest(rows) })

test('a round that cannot be trusted is refused, and nothing is written', () => {
  test.slow()
  const out = temp('data')
  const good = build('--results', copy(), '--rounds', samples, '--out', out)
  expect(good.stderr).toBe('')
  expect(good.status).toBe(0)
  expect(load(out, 'three')).toMatchObject({ sample: false, folder: 'results/cluster-ours/1', plain: { sample: false } })
  const before = bytes(out)

  const [three, one, plain, alone_, part_, makers] = ['cluster-ours/1', 'vx/h-1/judged', 'cluster-plain-old/1', 'plain-0.1.19-1', 'one-of-three', 'rented-controls/c-makers/judged']
  const talk_ = 'stock/1'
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
    ['a server without a machine, and nobody says when it ran again', /no time of virtax on server 1/, (at) => edit(at, `${three}/times.json`, (t) => t.replace('"server":1', '"server":4'))],
    ['a server without a machine, and its virtax was not seen again', /no time of virtax on server 1/, (at) => edit(at, `${three}/times.json`, (t) => t.replace(/("server":1,"unit_ns":)\d+/, '$1null'))],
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
    // One real server.
    ['no timing file', /two-seconds\.txt/, (at) => rmSync(join(at, 'rented/two-seconds.txt'))],
    ['no time for the drives', /two-seconds\.txt/, (at) => edit(at, 'rented/two-seconds.txt', (t) => t.replace(/^FACT .*within-drives.*$/m, ''))],
    ['a different column', /two-seconds\.txt/, (at) => edit(at, 'rented/two-seconds.txt', (t) => t.replace('ms  r-1', 'ms  r-2'))],
    ['wrong total in the table', /two-seconds\.txt/, (at) => edit(at, 'rented/two-seconds.txt', (t) => t.replace(/judges found  \d+/, 'judges found  0'))],
    ['a bad upper bound alone', /two-seconds\.txt.*silence/, (at) => edit(at, 'rented/two-seconds.txt', (t) =>
      t.replace(/(until stop  \d+ to |within-stop.*?"worst":)(\d+)/g, (_, start, n) => start + (Number(n) + 1)))],
    ['the parts disagree with the silence', /two-seconds\.txt.*silence/, (at) => edit(at, 'rented/two-seconds.txt', (t) =>
      t.replace(/(until linux  |within-linux.*?"value":)(\d+)/g, (_, start, n) => start + (Number(n) + 1)))],
    ['a real server, and no word on how many machines it had', /steps\.txt.*kept\.txt/, (at) => rmSync(join(at, 'rented/r-1/kept.txt'))],
    ['a real server beside a virtual one', /real server.*virtual/, (at) => edit(at, `${makers}/1-panic/meta.json`, (t) => t.replace('"rig": "metal"', '"rig": "qemu"'))],
    ['virtax alone on a real server, and the wait on the old connection ended well', /must be lost/, (at) => edit(at, `${makers}/1-panic/events.jsonl`, (t) => t.replace('new_start', 'answered'))],
    ['virtax alone on a real server, and the judges do not say that it started anew', /guest_restarted/, (at) => edit(at, `${makers}/rounds.jsonl`, (t) => t.replaceAll('guest_restarted', 'no_answer'))],
    ['virtax alone on a real server, and the facts count another number of crashes', /0 of 1.*0 of 2|0 of 2.*0 of 1/, (at) => edit(at, 'facts.json', (t) => t.replace(/("rented-controls-went-on-metal-plain".*?"n": ?)1/s, '$12'))],
    // Jobs on public computers.
    ['a job without its files', /job-3/, (at) => rmSync(join(at, 'jobs/job-3'), { recursive: true })],
    ['a lost job without its files', /lost-2-4/, (at) => rmSync(join(at, 'jobs/lost-2-4'), { recursive: true })],
    ['files of a job that the list does not have', /no line for job-2/, (at) => cpSync(join(at, 'jobs/job-1'), join(at, 'jobs/job-2'), { recursive: true })],
    ['a job in which another start of the machine answered', /job-3/, (at) => edit(at, 'jobs/job-3/caller.jsonl', (t) => t.replace(/("boot":")sample-boot-3("\}\}\n[^\n]*\n)$/, '$1sample-boot-5$2'))],
    ['a job whose connection broke', /job-1/, (at) => edit(at, 'jobs/job-1/caller.jsonl', (t) => t.replace('time is over', 'ConnectionResetError'))],
    ['a job that ended before the crash', /job-1/, (at) => edit(at, 'jobs/job-1/meta.json', (t) => t.replace(/"crash_ns": \d+/, '"crash_ns": 9999999999999999'))],
    ['a lost job, and its files say that nothing was lost', /lost-2-4/, (at) => edit(at, 'jobs/lost-2-4/caller.jsonl', (t) => t.replace('TimeoutError: no answer', 'time is over'))],
    ['a lost job whose last answer came at another time', /lost-2-4 came after 9\.9 s.*after 4\.1 s/, (at) => edit(at, 'jobs/all-rounds.txt', (t) => t.replace(/(LOST: .* )4\.1/, '$19.9'))],
    ['a job of another build', /more than one build/, (at) => edit(at, 'jobs/job-3/meta.json', (t) => t.replace('sample.2', 'sample.3'))],
    ['a job with a verdict that does not exist', /"GONE"/, (at) => edit(at, 'jobs/all-rounds.txt', (t) => t.replace('LOST:', 'GONE:'))],
    ['jobs of which another number is counted', /3 of 3.*2 of 3/, (at) => { for (const name of ['facts.json', 'jobs/all-rounds.txt']) edit(at, name, (t) => t.replace(/("jobs-carried-on".*?"value": ?)2/s, '$13')) }],
    ['jobs of which fewer are lost in the count', /0 of 3.*1 of 3/, (at) => { for (const name of ['facts.json', 'jobs/all-rounds.txt']) edit(at, name, (t) => t.replace(/("jobs-lost".*?"value": ?)1/s, '$10')) }],
    ['jobs of which one without a verdict is not told', /2 of 6.*3 of 6/, (at) => { for (const name of ['facts.json', 'jobs/all-rounds.txt']) edit(at, name, (t) => t.replace(/("jobs-not-judged".*?"value": ?)3/s, '$12')) }],
    ['jobs without the count of the lost ones', /has 0 counts/, (at) => edit(at, 'facts.json', (t) => t.replace('"jobs-lost"', '"jobs-other"'))],
    ['jobs without a word on the kind of the server', /virtual computer/, (at) => edit(at, 'jobs/summary.txt', (t) => t.replace('the server is a virtual computer', 'the server is one'))],
    ['jobs with virtax alone, and one kept its machine', /must be lost/, (at) => {
      edit(at, 'jobs-plain/counted.txt', (t) => t.replace(/( {2}plain virtax v0\.1\.20: connection reset, boot id )different, value gone/, '$1same, value kept').replace('"value":2', '"value":1'))
      edit(at, 'facts.json', (t) => t.replace(/("jobs-plain-lost".*?"value": ?)2/s, '$11'))
    }],
    ['jobs with virtax alone, and one is not counted', /2 of 2.*1 of 2/, (at) => edit(at, 'jobs-plain/counted.txt', (t) => t.replace('CONTROL plain', 'INCOMPLETE plain'))],
    ['jobs with virtax alone, and it is not the published one', /published/, (at) => edit(at, 'jobs-plain/counted.txt', (t) => t.replaceAll('v0.1.20', 'v0.1.20+ayw.1'))],
    // The same crash with another build.
    ['another build, and one server less crashed', /not the same crash/, (at) => edit(at, 'next/all/summary.txt', (t) => t.replace('server 3: crashed', 'server 3: stayed up, not crashed'))],
    ['another build that has no name', /does not name its build/, (at) => edit(at, 'next/all/summary.txt', (t) => t.replace(', built from nothing.', '.'))],
    ['another build, and a run of it is not counted', /2.*3/, (at) => edit(at, 'next/all/summary.txt', (t) => t.replace('run 2, as planned', 'run 2, as planned\nrun 3, as planned'))],
    ['another build, and one more machine went on in the count', /5 of 5.*4 of 4/, (at) => { for (const name of ['facts.json', 'next/all/summary.txt']) edit(at, name, (t) => t.replace(/("next-all-went-on".*?"value": ?)4(.*?"n": ?)4/s, '$15$25')) }],
    // A long series under several loads.
    ['a long series, and its count leaves a round out', /each of the 4 rounds/, (at) => edit(at, 'loads/counted.txt', (t) => t.replace(/^q-2 .*\n/m, ''))],
    ['a long series, and a round of it was not whole', /each of the 4 rounds/, (at) => edit(at, 'loads/counted.txt', (t) => t.replace('q-2 net: whole', 'q-2 net: not whole'))],
    ['a long series, and its count has another wait', /q-2 waited 2399 ms.*2400 ms/, (at) => edit(at, 'loads/counted.txt', (t) => t.replace('for 2400 ms', 'for 2399 ms'))],
    ['a long series, and a round had another load', /q-2 under the load net.*idle/, (at) => edit(at, 'loads/order.txt', (t) => t.replace('q-2 2 net', 'q-2 2 idle'))],
    ['a long series, and the word of a round is another one', /q-2 whole.*LOST/, (at) => edit(at, 'loads/q-2/word.txt', (t) => t.replace('WHOLE', 'LOST'))],
    ['a long series, and the judges say FAIL of one round', /4 of 4.*3 of 4/, (at) => edit(at, 'loads/q-3/judged/rounds.jsonl', (t) => t.replace('"verdict":"PASS","reason":"crash_survived"', '"verdict":"FAIL","reason":"crash_survived"'))],
    ['a long series, and one load has another count', /1 of 2.*2 of 2/, (at) => { for (const name of ['facts.json', 'loads/counted.txt']) edit(at, name, (t) => t.replace(/("loads-net-after-4".*?"value": ?)2/s, '$11')) }],
    ['a long series, and its own count is another one than that of the judges', /3 of 4.*4 of 4/, (at) => { for (const name of ['facts.json', 'loads/counted.txt']) edit(at, name, (t) => t.replace(/("loads-went-on-after-4".*?"value": ?)4/s, '$13')) }],
    ['a long series, and the facts have another shortest wait', /1800 of 3200.*1900 of 3200/, (at) => { for (const name of ['facts.json', 'loads/counted.txt']) edit(at, name, (t) => t.replace(/("loads-silent-after-4".*?"worst": ?)1900/s, '$11800')) }],
    ['a long series, and more callers waited for long in the facts', /loads-over-three says 2, .* 1$/m, (at) => { for (const name of ['facts.json', 'loads/counted.txt']) edit(at, name, (t) => t.replace(/("loads-over-three".*?"value": ?)1/s, '$12')) }],
    ['a long series, and its README does not have one of the loads', /has the loads idle, and/, (at) => edit(at, 'loads/README.md', (t) => t.replace('`net`: ', 'net: '))],
    ['a long series, and its README does not say how sure the share is', /95% confidence/, (at) => edit(at, 'loads/README.md', (t) => t.replace('95% confidence', 'confidence'))],
    ['a long series, and a caller waited for longer than the drawing is high', /drawing ends at 4000 ms/, (at) => {
      put(join(at, 'loads/q-3'), Object.fromEntries(Object.entries(rented(true, 1100, 7300)).map(([name, text]) => [name, text.replace(/"sample": ?true/g, '"sample":false')])))
      for (const name of ['facts.json', 'loads/counted.txt']) edit(at, name, (t) => t.replace(/("loads-silent-after-4".*?"value": ?)3200/s, '$14300').replace('for 3200 ms', 'for 4300 ms'))
      edit(at, 'facts.json', (t) => t.replace(/("loads-silence-q-3".*?"value": ?)3200/s, '$14300'))
    }],
    // The open transaction.
    ['a transaction without its text', /no 1-panic-clients\/psql\.txt/, (at) => rmSync(join(at, `${talk_}-ours/1-panic-clients/psql.txt`))],
    ['a transaction, and another process answers after the crash', /41.*42|42.*41/, (at) => edit(at, `${talk_}-ours/1-panic-clients/psql.txt`, (t) => t.replace(/(3\.861 +)41 /, '$142 '))],
    ['a transaction, and another start of Postgres answers after the crash', /another process, transaction or start/, (at) => edit(at, `${talk_}-ours/1-panic-clients/psql.txt`, (t) => t.replace(/(3\.861 .*? )2026-12-23 00:00:01/, '$12026-12-23 00:00:04'))],
    ['a transaction that is not committed', /COMMIT/, (at) => edit(at, `${talk_}-ours/1-panic-clients/psql.txt`, (t) => t.replace(/ +4\.316 {2}COMMIT\n/, ''))],
    ['a transaction that begins elsewhere', /BEGIN/, (at) => edit(at, `${talk_}-ours/1-panic-clients/psql.txt`, (t) => t.replace('postgres=# BEGIN;', 'postgres=# START;'))],
    ['a transaction without a panic', /Kernel panic/, (at) => edit(at, `${talk_}-plain/1-panic-clients/psql.txt`, (t) => t.replace('Kernel panic', 'Kernel picnic'))],
    ['a transaction that goes back in time', /back in time/, (at) => edit(at, `${talk_}-ours/1-panic-clients/psql.txt`, (t) => t.replace(' 4.310 ', ' 3.310 '))],
    ['a transaction, and the judges say FAIL', /judges say FAIL/, (at) => edit(at, `${talk_}-ours/rounds.jsonl`, (t) => t.replace('"verdict":"PASS","reasons":["sessions', '"verdict":"FAIL","reasons":["sessions'))],
    ['a transaction that virtax alone kept', /must be lost/, (at) => put(join(at, `${talk_}-plain/1-panic-clients`), { 'psql.txt': readFileSync(join(at, `${talk_}-ours/1-panic-clients/psql.txt`), 'utf8') })],
    ['a transaction, and the other side is not the published virtax', /published/, (at) => edit(at, `${talk_}-plain/1-panic/meta.json`, (t) => t.replace('vx 0.1.19,', 'vx 0.1.19+ayw.1,'))],
    ['a transaction, and the rounds were counted in another way', /2 of 2.*1 of 2|1 of 2.*2 of 2/, (at) => edit(at, 'stock/again.txt', (t) => t.replace('2-ours panic    PASS', '2-ours panic    FAIL'))],
    ['a transaction, and the count is of another virtax', /vx 0\.1\.19\+sample/, (at) => edit(at, 'facts.json', (t) => t.replace(/("stock-went-on-ours".*?)\(vx 0\.1\.19\+sample\)/s, '$1(vx 0.1.19+other)'))],
    // What a Kubernetes saw, of which there are only the lines of again.txt.
    ['a Kubernetes, and it saw a change after one crash', /2 of 2.*1 of 2|1 of 2.*2 of 2/, (at) => edit(at, 'k3s/again.txt', (t) => t.replace('PASS        2/2    3/3', 'FAIL        2/2    2/3'))],
    ['a Kubernetes that saw nothing, and a container is another one', /does not agree with itself/, (at) => edit(at, 'k3s/again.txt', (t) => t.replace('PASS        2/2    3/3', 'PASS        2/2    2/3'))],
    ['a Kubernetes, and virtax alone kept a container', /1 are the same/, (at) => edit(at, 'k3s/again.txt', (t) => t.replace('FAIL        0/2    0/3', 'FAIL        0/2    1/3'))],
    ['a Kubernetes, and a session of its users ended', /2 of 2.*1 of 2|1 of 2.*2 of 2/, (at) => edit(at, 'k3s/again.txt', (t) => t.replace('1-ours panic    PASS        yes', '1-ours panic    FAIL        no'))],
    ['a Kubernetes, and nothing of what it said', /what Kubernetes said/, (at) => edit(at, 'k3s/again.txt', (t) => t.replace('What Kubernetes said:', ''))],
    ['a Kubernetes, and the other side is not the published virtax', /published/, (at) => edit(at, 'facts.json', (t) => t.replace(/("k3s-went-on-plain".*?)\(vx 0\.1\.19\)/s, '$1(vx 0.1.19+ayw.1)'))],
    ['a Kubernetes on a server that nobody calls virtual', /virtual server/, (at) => edit(at, 'facts.json', (t) => t.replace(/("k3s-went-on-ours".*?)a virtual server/s, '$1a server'))],
    // One of three servers, of which there is only the count.
    ['one of three without a folder', /not there/, (at) => rmSync(join(at, part_), { recursive: true })],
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
    const bad = build('--results', at, '--rounds', samples, '--out', out)
    expect.soft(bad.stderr, name).toMatch(reason)
    expect.soft(bad.stderr, name).toMatch(/^refused /)
    expect.soft(bad.status, name).toBe(1)
    expect.soft(bytes(out), name).toEqual(before)
    rmSync(at, { recursive: true })
  }
  console.log(`refusals checked: ${faults.length}`)
})

test('without the sentence about the fourth server three servers are refused, and every run without the name of the 100-round build', () => {
  const [docs, out] = [temp('docs'), temp('data')]
  const text = readFileSync(join(site, '..', 'docs', 'CLUSTER-TEST.md'), 'utf8')
  writeFileSync(join(docs, 'CLUSTER-TEST.md'), text)
  writeFileSync(join(docs, 'LIMITS.md'), 'In these cases the 100-round build, `0123456789ab`, says yes.\n')
  expect(build('--results', copy(), '--rounds', samples, '--docs', docs, '--out', out)).toMatchObject({ status: 0, stderr: '' })
  const before = bytes(out)
  edit(docs, 'CLUSTER-TEST.md', (all) => all.replace(/^.*fourth server.*stays up.*\n/m, ''))
  expect(build('--results', copy(), '--rounds', samples, '--docs', docs, '--out', out)).toMatchObject({ status: 1, stderr: expect.stringMatching(/^refused .*fourth server/) })
  writeFileSync(join(docs, 'CLUSTER-TEST.md'), text)
  edit(docs, 'LIMITS.md', (all) => all.replace('the 100-round build, ', ''))
  expect(build('--results', copy(), '--rounds', samples, '--docs', docs, '--out', out)).toMatchObject({ status: 1, stderr: expect.stringMatching(/^refused .*LIMITS\.md does not say which build is the 100-round build/) })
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
    expect(build('--results', at, '--rounds', samples, '--out', out).stderr, name).toBe('')
    expect(load(out, 'three').silences, name).toEqual([[4000, 5200]])
  }
  // A machine that is slow once more after it came back. The judges let it pass, and the page shows it.
  const [at, out] = [copy(), temp('data')]
  put(join(at, 'cluster-ours/1/1-panic'), talked(count(1200, 4000, 5200, 10_000).filter(({ t }) => t! <= 5200 || t! >= 5900).map((row) => (row.t === 5900 ? { asked: 5202, t: 5900, count: 0 } : row))
    .map((row, i, all) => (row.count === 0 ? { ...row, count: all[i - 1]!.count + 1 } : row))))
  expect(build('--results', at, '--rounds', samples, '--out', out).stderr).toBe('')
  expect(load(out, 'three')).toMatchObject({ silences: [[4000, 5200], [5200, 5900]], pause_ms: 1200, then_ms: 700 })
})

// How often a machine went on stands in the README, in the pages of docs/ with its other tests, and on the page. Each such count of
// the two is on the page too, or here with the reason why not. And all of them say what results/facts.json says.
const elsewhere: Record<string, string> = {
  'ways-to-die-ours-hang-went-on': 'the server hung, and the page has only panics',
  'rented-controls-1-went-on-metal-35828c8b-35828c8b': 'a part of my change was left out',
  'rented-controls-2-went-on-metal-59704e32-59704e32': 'a part of my change was left out',
  'rented-1-went-on-metal-35828c8b-35828c8b': 'an earlier build on the same server, and the page has the rounds of the two after it',
  'rented-traps-1-went-on': 'eight machines at once, and the page shows one',
  'rented-traps-2-went-on': 'eight machines at once, and the page shows one',
  'rented-4-old-went-on': 'the connection of another machine in ten of the 100 rounds, and the page shows the one that is judged',
  'rented-commit-1-went-on': 'one crash for one COMMIT, and no series',
  'three-disks-went-on': 'a machine with three disks, and no round of it is on the page',
  'away-ours-59704e324-went-on': 'the machine was moved after the crash',
  'dozens-1-went-on': '32 machines at once, and the page shows one',
  'dozens-2-went-on': '32 machines at once, and the page shows one',
  'dozens-plain-2-went-on': '32 machines at once, and the page shows one',
  'left-interrupt-planted-went-on': 'two waiting interrupts were planted, and no round of them is on the page',
  'left-interrupt-planted-without-went-on': 'two waiting interrupts were planted, and no round of them is on the page',
  'images-1-went-on': 'six other images, one crash each, and no round of them is on the page',
  'images-plain-1-went-on': 'six other images, one crash each, and no round of them is on the page',
  'plain-0.1.24-lost': 'the same crash with a later release of virtax, and the page has the one of v0.1.21',
  'plain-0.1.29-lost': 'the same crash with a later release of virtax, and the page has the one of v0.1.21',
  'plain-0.1.30-lost': 'the same crash with a later release of virtax, and the page has the one of v0.1.21',
  'points-again-10s-list-went-on': 'beside virtax\'s saved points, and the page has no round with them',
  'points-again-10s-list-connection-went-on': 'beside virtax\'s saved points, and the page has no round with them',
  'points-rounds-ours-went-on': 'beside virtax\'s saved points, and the page has no round with them',
  'points-rounds-ours-connection-went-on': 'beside virtax\'s saved points, and the page has no round with them',
  'points-again-ours-went-on': 'beside virtax\'s saved points, and the page has no round with them',
  'points-again-ours-connection-went-on': 'beside virtax\'s saved points, and the page has no round with them',
  'github-long-went-on': 'the long series on GitHub\'s computers, asked 600 s after each crash, and the page has no round of it',
  'change-again-went-on': 'a side build that is not the one handed in, and the page has no round of it',
  'change-one-went-on': 'a side build that is not the one handed in, and the page has no round of it',
  'change-eight-went-on': 'a side build that is not the one handed in, and the page has no round of it',
}
type Facts = Record<string, { value: number; n: number; unit: string; source_line: string }>
// A sentence can say it in words when all of them went on: "after our three crashes", "after each of the 3 crashes", "in one Postgres test",
// "an open Postgres transaction committed".
const inWords = (line: string, { value, n }: { value: number; n: number }): boolean =>
  value === n && (new RegExp(`\\b(${['no', 'one', 'two', 'three'][n] ?? n}|each of the ${n}) (crash(es)?|Postgres tests?)\\b`).test(line) ||
    (n === 1 && /^An open \[Postgres transaction\]\([^)]*\) committed after /.test(line)))
function differences(readme: string, facts: Facts, series: Series[], own: string[]): string[] {
  const found: string[] = []
  // In facts.json a count can also be the one of the machines that were lost.
  const onPage = new Map<string, string>()
  const sides = series.flatMap((one) => (one.plain ? [one, one.plain] : [one]))
  for (const { went_on, of } of [...sides, ...sides.flatMap((one) => ('unchanged' in one ? [{ went_on: one.unchanged, of: one.of }] : []))]) {
    const at = went_on.path.endsWith('/facts.json') ? /"([^"]+)": \{/.exec(own[went_on.line - 1]!)?.[1] : undefined
    const id = at ?? Object.keys(facts).find((one) => facts[one]!.source_line === `${went_on.path}:${went_on.line}`) ?? `${went_on.path}:${went_on.line}`
    onPage.set(id, `${went_on.value} of ${of.value}`)
  }
  for (const [id, said] of onPage) {
    const fact = facts[id]
    const holds = fact && [`${fact.value} of ${fact.n}`, ...(/^crashes planted.* lost|: unchanged virtax .* lost|and judged, in which/.test(fact.unit) ? [`${fact.n - fact.value} of ${fact.n}`] : [])]
    if (!holds?.includes(said)) found.push(`the page says ${said}, and ${id} in facts.json ${holds?.[0] ?? 'is not there'}`)
  }
  for (const line of readme.split('\n')) {
    for (const id of [...line.matchAll(/<!-- fact: ([^>]*?) -->/g)].flatMap(([, ids]) => ids!.split(/, */))) {
      const fact = facts[id]
      if (id.endsWith('-lost-silent-after')) {
        const after = series.flatMap((one) => ('jobs' in one ? one.jobs!.lost.map((lost) => lost.after) : []))
        if (!after.some((s) => Number(s) === fact?.value && line.includes(`${s} s`))) found.push(`the README and the page do not both say when the last answer of ${id} came`)
      }
      if (!/-(went|carried)-on(-|$)/.test(id) && !(id.endsWith('-lost') && fact?.unit.startsWith('crashes planted'))) continue
      // The page names each lost job by itself, and build-run.ts holds their number against this fact.
      const jobs = series.some((one) => 'jobs' in one && one.jobs!.lost.length === fact?.value && facts[id]!.source_line.startsWith(`${one.folder}/`))
      if (!onPage.has(id) && !(id in elsewhere) && !jobs) found.push(`the README has ${id}, and the page does not`)
      if (!jobs && !line.includes(`${fact?.value} of ${fact?.n}`) && !(fact && inWords(line, fact))) found.push(`the README does not say ${fact?.value} of ${fact?.n} beside ${id}`)
    }
  }
  return found
}

test('the README and the page say the same of how often a machine went on', () => {
  const repo = join(site, '..')
  const out = temp('data')
  expect(build('--out', out).stderr).toBe('')
  const text = readFileSync(join(repo, 'results', 'facts.json'), 'utf8')
  const [readme, facts, own] = [['README.md', 'docs/EARLIER-BUILDS.md', 'docs/MORE-TESTS.md', 'docs/TESTS.md'].map((name) => readFileSync(join(repo, name), 'utf8')).join('\n'), JSON.parse(text) as Facts, text.split('\n')]
  const series = Object.keys(rounds).map((id) => load(out, id) as Series)
  expect(differences(readme, facts, series, own)).toEqual([])
  expect(series.length).toBeGreaterThan(5)
  const { least, most } = (series.find(({ id }) => id === 'real') as Run).plain.anew!
  expect(readme).toContain(`| A new connection: from the order to crash to its first answer | ${least.ms.toLocaleString('en-US')} to ${most.ms.toLocaleString('en-US')} ms `)

  // Each of these has to be found.
  const [three, jobs] = [series.find(({ id }) => id === 'three')!, series.find(({ id }) => id === 'public') as Tally]
  const said = `${jobs.went_on.value} of ${jobs.of.value}`
  expect(readme).toContain(said)
  expect(differences(readme.replaceAll(said, '5 of 5'), facts, series, own).join()).toMatch(/README does not say .* beside ours-public-carried-on/)
  expect(differences(readme, facts, series.map((one) => (one === jobs ? { ...jobs, went_on: { ...jobs.went_on, value: 5 }, of: { ...jobs.of, value: 5 } } : one)), own).join()).toMatch(/the page says 5 of 5/)
  expect(differences(readme, facts, series.filter((one) => one !== three), own).join()).toMatch(/README has three-59704e324-all-went-on, and the page does not/)
  expect(readme).toContain('one Postgres test')
  expect(differences(readme.replace('one Postgres test', 'two Postgres tests'), facts, series, own).join()).toMatch(/README does not say 1 of 1 beside rented-commit-1-went-on/)
  expect(readme).toContain('| 3 of 3 crashes <')
  expect(differences(readme.replace('| 3 of 3 crashes <', '| 2 of 3 crashes <'), facts, series, own).join()).toMatch(/README does not say 3 of 3 beside rented-2-went-on/)
  expect(differences(readme, facts, series.map((one) => (one === jobs ? { ...jobs, jobs: { ...jobs.jobs!, lost: jobs.jobs!.lost.map((lost) => ({ ...lost, after: '1.0' })) } } : one)), own).join()).toMatch(/when the last answer/)
})

// The rounds of this repository, as they are. Each link that the page makes of them leads to a line that git holds.
test('the recorded rounds of this repository are taken', () => {
  const repo = join(site, '..')
  const results = join(repo, 'results')
  const out = temp('data')
  const made = build('--out', out)
  expect(made.stderr).toBe('')
  const git = (...args: string[]) => spawnSync('git', args, { cwd: repo, encoding: 'utf8', maxBuffer: 1 << 26 })
  const held = new Map<string, string[]>()
  for (const id of Object.keys(rounds)) {
    const run: Series = load(out, id)
    const [plain, jobs] = [run.plain, 'jobs' in run ? run.jobs as Tally['jobs'] : undefined]
    expect(run.sample).toBe(false)
    // Every one went on, but for the lost ones that the page names. With virtax alone none did.
    expect(run.went_on.value + (jobs?.lost.length ?? 0)).toBe(run.of.value)
    if (id === 'public' || rounds[id]!.like) expect(plain?.went_on.value ?? 0).toBe(0)
    else expect(plain!.went_on.value).toBe(0)
    // Of several machines on one server the judges looked at one. The first page says that all of them went on.
    if (isRun(run) && run.on_server) {
      const steps = readFileSync(join(repo, run.folder, run.on_server.file), 'utf8')
      expect(new Set([...steps.matchAll(/ machine (\w+) goes on$/gm)].map(([, one]) => one)).size, id).toBe(run.on_server.value)
    }
    for (const { file, line, to, holds } of places(run)) {
      const kept = [run, plain, run.went_on, run.of, plain?.went_on, plain?.of, run.writes?.kept, plain?.writes?.kept, run.longest, ...(isRun(run) ? [run.open, run.storage, run.caller, run.third] : []), ...(jobs ? [jobs.place, jobs.unjudged, jobs.cause, ...jobs.lost, ...jobs.unjudged.why] : []), ...('loads' in run ? Object.values(inLoads(run.loads as Loads)).flat() : [])]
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
  expect(build('--results', sample, '--rounds', samples, '--out', out)).toMatchObject({ status: 1, stderr: expect.stringMatching(/sample/) })
  expect(readdirSync(out)).toEqual([])
  // The makers of the sample are the ones that the tests above change.
  expect([cluster(true), cluster(false), single(1), alone(), session(true), jobs()].every((made) => Object.keys(made).length > 2)).toBe(true)
})
