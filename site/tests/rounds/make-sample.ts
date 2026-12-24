// Writes the sample: made-up rounds in the form in which results/ keeps the recorded ones, and every one of them says so.
// It holds what the page can show and the recorded rounds do not show yet: long numbers, and a whole server after the crash.
import { mkdirSync, rmSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { pathToFileURL } from 'node:url'

export const note = 'sample, not a run: made by make-sample.ts'
const commit = '0636515b3e3cdd315459a1f82685ebc284210f11'
const build = 'vx 0.1.19+sample, built from nothing.'
const published = 'vx 0.1.19, built from nothing.'
const PANIC = 'Kernel panic - not syncing: sysrq triggered crash'

type Files = Record<string, string>
// One question of the caller, and its answer when one came. All times are on the clock of the round.
export type Asked = { asked: number; t?: number; count: number }

const json = (value: object) => JSON.stringify({ sample: true, note, ...value }, null, 2) + '\n'
const jsonl = (rows: object[]) => rows.map((row) => JSON.stringify({ sample: true, ...row }) + '\n').join('')

// An answer every 100 ms, none during the pause, and the caller asks again at once. The steps have a fixed size, so that the
// folder never changes. Without a comeback the last question has no answer.
export function count(first: number, panic: number, back: number, end: number): Asked[] {
  const rows: Asked[] = []
  let [now, seed] = [first, first]
  for (let step = 0; step <= Math.min(end, back === Infinity ? panic : end); step += 100) {
    if (step > panic && step < back) continue
    const t = step > panic && step - 100 < back ? back : step
    if (t === back) now += 1
    else if (t > 0) {
      seed = (seed * 1103515245 + 12345) % 2147483648
      now += 33 + (seed % 9)
    }
    rows.push({ asked: rows.length === 0 ? 0 : rows.at(-1)!.t! + 2, t, count: now })
  }
  if (back === Infinity) rows.push({ asked: rows.at(-1)!.t! + 2, count: now + 1 })
  return rows
}

export const caller = (rows: Asked[]) => jsonl(rows.map(({ asked, count }) => ({ op: 'work', count, t_ms: asked })))
export const guest = (rows: Asked[]) => jsonl(rows.flatMap(({ t, count }) => (t === undefined ? [] : [{ op: 'work', count, t_ms: t }])))

const panicAt = (seconds: number) => `[   ${seconds.toFixed(6)}] ${PANIC}`
const console_ = (seconds: number, second: boolean) =>
  `[   ${(seconds - 2).toFixed(6)}] as-you-were round sample\n${panicAt(seconds)}\n` +
  `[    0.000000] Linux version 7.0.0-sample\n[    0.005554] Kernel command line: ${second ? 'elfcorehdr=0x100000000' : ''}\n`

const said = (round: number, rows: Asked[], ours: boolean, silence: number) => ({
  round, case: 'panic', by_hand: [], console_scan: 'checked', key_scan: 'checked', hits: 1, rig: 'qemu',
  expected: ours ? 'PASS' : 'FAIL', verdict: ours ? 'PASS' : 'FAIL', reason: ours ? 'crash_survived' : 'guest_restarted',
  reasons: ours ? ['crash_survived'] : ['guest_restarted', 'connection_reset', 'machine_started_again'],
  confirmed: rows.findLast((row) => row.t !== undefined)!.count, on_disk: ours ? rows.at(-1)!.count : 0, silence_ms: silence,
})
const meta = (version: string, more: object) => json({
  case: 'panic', rig: 'qemu', by_hand: [], virtax: version, provenance: { commit, cpu: 'AMD EPYC, a sample', date_utc: '2026-12-23T00:00:00Z' }, ...more,
})
const event = (step: string, t_ms: number, server: number, data: object = {}) => ({ step, t_ms, server, data })

// Three servers crash together. Two of them have a machine, and the first machine is the one that is shown.
export function cluster(ours: boolean): Files {
  const [ns, panic, back, end] = [5_000_000_000_000, 4000, ours ? 5200 : Infinity, 10_000]
  const at = (t: number) => ns + t * 1_000_000
  const machines = [{ n: 1, on: 2, late: 0 }, { n: 2, on: 3, late: 24 }]
  const files: Files = {}
  const judged: object[] = []
  const told: Record<string, object> = {}
  for (const { n, on, late } of machines) {
    const rows = count(1200, panic, back, end)
    const slot = 59 + on
    const silence = ours ? back - panic : 7000
    files[`${n}-panic/caller.jsonl`] = caller(rows)
    files[`${n}-panic/guest.jsonl`] = guest(rows)
    files[`${n}-panic/console-${slot}.log`] = console_(87 + on / 1000, ours)
    files[`${n}-panic/meta.json`] = meta(ours ? build : published, { server: slot, start_ns: at(late) })
    files[`${n}-panic/events.jsonl`] = jsonl([event('open', 0, 0), ...(ours ? [event('stream', end, 0, { result: 'continuous' })] : [event('traffic_stopped', 9000, 0, { reason: 'ConnectionResetError' }), event('stream', end, 0, { result: 'original_connection_lost' })])])
    files[`${n}-panic/verdict.json`] = json({ verdict: 'INCOMPLETE', reason: 'recovery_checks_pending' })
    judged.push({ round: n, case: 'live', verdict: 'PASS' }, said(n, rows, ours, silence))
    told[n] = { on: `worker-${on}`, start_ns: at(late), silence_ms: silence, verdict: ours ? 'PASS' : 'FAIL' }
  }
  files['rounds.jsonl'] = jsonl(judged)
  files['verdict.json'] = json({ verdict: ours ? 'PASS' : 'FAIL', kept: ours ? 2 : 0, of: 2, machines: told })
  files['crash.jsonl'] = jsonl([1, 2, 3].map((server) => ({
    server, panic: panicAt(87 + server / 1000), planted: 'sysrq', panic_seen_ns: at(panic + 3 + (server - 1) * 8),
    back: ours ? 'second_linux' : 'reset', back_ns: at(panic + 612 + (server - 1) * 24),
  }))) + jsonl([{ panic_window_ns: 16_000_000 }])
  return files
}

// One server crashes, in the form of a round of tests/rounds/run.py. This one also comes back as a whole server.
export function single(id: number, first = 500, back = 4100): Files {
  const [panic, end] = [3000, 8000]
  const rows = count(first, panic, back, end)
  const dir = `judged/${id}-panic`
  return {
    [`${dir}/caller.jsonl`]: caller(rows),
    [`${dir}/guest.jsonl`]: guest(rows),
    [`${dir}/console-1.log`]: console_(48, true),
    [`${dir}/meta.json`]: meta(build, { server: 1, start_ns: 9_000_000_000_000 }),
    [`${dir}/events.jsonl`]: jsonl([
      event('open', 0, 0),
      event('panic', 3008, 1, { asked_ms: 2800, seen_ms: 3003, line: panicAt(48), console: 'console-1.log', planted: 'sysrq' }),
      event('second_linux', 4200, 1), event('kernel_changed', 4210, 1),
      event('full_server', 4380, 1), event('protected', 6900, 1),
      event('stream', end, 0, { result: 'continuous' }),
    ]),
    [`${dir}/verdict.json`]: json({ verdict: 'INCOMPLETE', reason: 'recovery_checks_pending' }),
    'steps.txt': `${note}\n   870 ms the worker is told of 3 machines\n`,
    'judged/rounds.jsonl': jsonl([{ round: id, case: 'live', verdict: 'PASS' }, said(id, rows, true, back - panic), { round: id, case: 'restart', verdict: 'FAIL' }]),
  }
}

// One server with virtax as its makers publish it, in the form of tests/rounds/plain.sh.
export function alone(): Files {
  const ns = 7_000_000_000_000
  const at = (t: number) => ns + t * 1_000_000
  const rows = count(300, 3000, Infinity, 9000)
  const lines = rows.flatMap(({ asked, t, count }, q) => [
    { ns: at(asked), asked: { q: q + 1 } },
    ...(t === undefined ? [] : [{ ns: at(t) + 1000, answer: { q: q + 1, count, boot: 'sample-boot-1' } }]),
  ])
  return {
    'start.jsonl': jsonl([{ ns: at(-900), answer: { q: 1, count: 299, boot: 'sample-boot-1' } }]),
    'caller.jsonl': jsonl([...lines, { ns: at(9000), end: 'ConnectionResetError: Connection reset by peer' }]),
    'after.jsonl': jsonl([{ ns: at(9500), end: 'TimeoutError: timed out' }, { ns: at(9600), answer: { q: 1, count: 1, boot: 'sample-boot-2' } }]),
    'console-1.txt': `\n${panicAt(13)}\n[    0.000000] Linux version 7.0.0-sample (sample)\n[    0.000000] Command line: BOOT_IMAGE=/sample ro\n[    0.000000] DMI: QEMU Standard PC\n`,
    'meta.json': json({ virtax: published, processor: 'AMD EPYC, a sample', utc: '2026-12-23T00:00:00Z', crash_ns: at(2900), planted: 1 }),
  }
}

const fact = (id: string, value: number, n: number, unit: string, worst: number | null = null) => ({ id, value, n, unit, worst, commit })
const lines = (title: string, rows: string[], facts: object[]) => [title, note, '', ...rows, '', ...facts.map((row) => `FACT ${JSON.stringify(row)}`)].join('\n') + '\n'

// What stands beside the rounds: the count over all of them, line by line, and once more in facts.json.
// One line for each machine, as tests/rounds/cluster_sum.py writes them. A machine whose server did not crash has a line too.
const row = (n: number, how: string) => `machine ${n} on worker-${n + 1}, 60.${n} s old: ${how}`
const kept = (n: number, seconds: number) => row(n, `PASS crash_survived; confirmed 1340, on its disk 1340; marker True; silent for ${seconds.toFixed(1)} s`)
const gone = (n: number) => row(n, 'FAIL guest_restarted, machine_started_again; confirmed 1340, on its disk 0; marker True; started again after 14.1 s')

function told(): Files {
  const sums: Record<string, { rows: string[]; facts: ReturnType<typeof fact>[] }> = {
    'cluster-ours/summary.txt': {
      rows: [kept(1, 1.2), kept(2, 1.2), 'PASS: 2 of 2 machines went on', kept(1, 1.3), kept(2, 1.4), 'PASS: 2 of 2 machines went on'],
      facts: [fact('cluster-ours-runs', 1, 1, 'runs'), fact('cluster-ours-went-on', 4, 4, 'machines', 2), fact('cluster-ours-silent-s', 1.2, 4, 'seconds', 1.4), fact('cluster-ours-confirmed-before-on-disk', 5358, 5358, 'writes')],
    },
    'cluster-plain-old/summary.txt': {
      rows: [gone(1), gone(2), 'FAIL: 0 of 2 machines went on; guest_restarted', gone(1), gone(2), 'FAIL: 0 of 2 machines went on; guest_restarted'],
      facts: [fact('cluster-plain-old-runs', 1, 1, 'runs'), fact('cluster-plain-old-went-on', 0, 4, 'machines', 0), fact('cluster-plain-old-confirmed-before-on-disk', 0, 5358, 'writes')],
    },
    'vx/again.txt': {
      rows: ['h-1    PASS        PASS        yes', 'h-2    PASS        PASS        yes'],
      facts: [fact('vx-silence-h-1', 1100, 1, 'ms without an answer'), fact('vx-silence-h-2', 1260, 1, 'ms without an answer'), fact('vx-went-on-qemu-sample', 2, 2, 'crashes of a virtual server after which the machine went on (vx 0.1.19+sample)')],
    },
  }
  const files: Files = {}
  const all: Record<string, object> = {}
  for (const [path, { rows, facts }] of Object.entries(sums)) {
    files[path] = lines(path, rows, facts)
    const text = files[path]!.split('\n')
    for (const { id, ...rest } of facts) {
      all[id] = { ...rest, run: path.split('/')[0], sample: true, source_line: `site/tests/rounds/sample/${path}:${text.findIndex((line) => line.includes(`"${id}"`)) + 1}` }
    }
  }
  const { id, ...rest } = fact('counted-plain-0.1.19', 2, 2, 'of the rounds: unchanged virtax v0.1.19 lost the machine', 2)
  all[id] = { ...rest, run: 'plain', sample: true, source_line: 'site/tests/rounds/sample/plain-0.1.19-1/meta.json:1' }
  files['facts.json'] = JSON.stringify(all, null, 2) + '\n'
  return files
}

export function put(dir: string, files: Files): void {
  for (const [name, text] of Object.entries(files)) {
    mkdirSync(dirname(join(dir, name)), { recursive: true })
    writeFileSync(join(dir, name), text)
  }
}

export function makeSample(root: string): void {
  rmSync(root, { recursive: true, force: true })
  put(root, told())
  put(join(root, 'cluster-ours', '1'), cluster(true))
  put(join(root, 'cluster-plain-old', '1'), cluster(false))
  put(join(root, 'vx', 'h-1'), single(1))
  put(join(root, 'vx', 'h-2'), single(2, 700, 4260))
  for (const n of [1, 2]) put(join(root, `plain-0.1.19-${n}`), alone())
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  makeSample(process.argv[2] ?? join(import.meta.dirname, 'sample'))
}
