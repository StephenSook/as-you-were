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

const said = (round: number, rows: Asked[], ours: boolean, silence: number, more: object = {}) => ({
  round, case: 'panic', by_hand: [], console_scan: 'checked', key_scan: 'checked', hits: 1, rig: 'qemu',
  expected: ours ? 'PASS' : 'FAIL', verdict: ours ? 'PASS' : 'FAIL', reason: ours ? 'crash_survived' : 'guest_restarted',
  reasons: ours ? ['crash_survived'] : ['guest_restarted', 'connection_reset', 'machine_started_again'],
  confirmed: rows.findLast((row) => row.t !== undefined)!.count, on_disk: ours ? rows.at(-1)!.count : 0, silence_ms: silence, ...more,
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
  // When each server was seen with virtax on it again. It is one line, as in the recorded rounds.
  files['times.json'] = jsonl([{ note, servers: [1, 2, 3].map((server) => ({ login_ns: at(panic + 1900 + server * 40), server, unit_ns: at(panic + 2060 + server * 40) })) }])
  return files
}

// Only one of the three servers crashes, with two machines on it. One more machine is on a server that stays up. The pages show
// the count of such a series and no film, so here is only what the count needs.
export function part(ours: boolean): Files {
  const verdict = ours ? 'PASS' : 'FAIL'
  const crashed = [3, 4].map((n) => said(n, count(1200, 4000, ours ? 5200 : Infinity, 10_000), ours, ours ? 1200 : 7000))
  return {
    '3-panic/meta.json': meta(ours ? build : published, { server: 62, start_ns: 5_000_000_000_000 }),
    'rounds.jsonl': jsonl([{ round: 9, case: 'live', verdict: 'PASS' }, ...crashed]),
    'verdict.json': json({
      verdict, kept: ours ? 3 : 1, of: 3,
      machines: { 3: { on: 'worker-3', case: 'panic', verdict }, 4: { on: 'worker-3', case: 'panic', verdict }, 9: { on: 'worker-2', case: 'live', verdict: 'PASS' } },
    }),
    'crash.jsonl': jsonl([{ server: 3, panic: panicAt(78), planted: 'sysrq', back: ours ? 'second_linux' : 'reset' }, { panic_window_ns: 0 }]),
    'servers.jsonl': jsonl([false, false, true].map((crash) => ({ crash }))),
  }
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

// One real server crashes, in the form of the rounds that were played on a rented one: it is server 2, and what it kept of its
// comeback is in kept.txt. The second Linux is seen long after the machine runs. With virtax alone nobody answers any more on
// the old connection, until another start of the machine answers on a new one.
export function rented(ours: boolean, first = 900, back = 5100): Files {
  const [panic, end, dir] = [3000, ours ? 13_000 : 72_000, 'judged/1-panic']
  const rows = count(first, panic, ours ? back : Infinity, end)
  const silence = ours ? back - panic : end - panic
  return {
    [`${dir}/caller.jsonl`]: caller(rows),
    [`${dir}/guest.jsonl`]: guest(rows),
    [`${dir}/console-2.log`]: console_(57, ours),
    [`${dir}/meta.json`]: meta(ours ? build : published, { rig: 'metal', server: 2, start_ns: 9_000_000_000_000 }),
    [`${dir}/events.jsonl`]: jsonl([
      event('open', 0, 0),
      event('panic', 3010, 2, { asked_ms: 2800, seen_ms: 3004, line: panicAt(57), console: 'console-2.log', planted: 'sysrq' }),
      ...(ours ? [event('second_linux', 12_600, 2), event('kernel_changed', 12_610, 2)] : [event('kernel_changed', 70_400, 2), event('new_connection', 71_000, 0, { word_ok: false })]),
      event('traffic_stopped', end, 0, { reason: ours ? 'answered' : 'new_start' }),
      event('stream', end, 0, { result: ours ? 'continuous' : 'missing_reply' }),
    ]),
    [`${dir}/verdict.json`]: json({ verdict: 'INCOMPLETE', reason: 'recovery_checks_pending' }),
    'kept.txt': `${note}\n${ours ? '   970 ms the worker is told of 1 machines' : 'cat: /run/raise/steps.txt: No such file or directory'}\n`,
    'judged/rounds.jsonl': jsonl([said(1, rows, ours, silence, { rig: 'metal', ...(ours ? {} : { reasons: ['guest_restarted', 'wrong_word', 'connection_reset', 'disk_lost_writes'] }) }), { round: 1, case: 'restart', verdict: 'FAIL' }]),
  }
}
const rentedReadme = `# Made-up crashes of a rented server\n\n${note}\n\nA machine counted and answered a caller on another server.\n\n**What it does not show.** One server. The caller was in the same data centre.\n`

// The real server once more, four times under two loads, in the form of the long series: a program of the series counted it, and its README
// says what each load was. [load, when the machine was back]
const played: [string, number][] = [['idle', 5000], ['net', 5400], ['net', 6200], ['idle', 4900]]
const loadsReadme = `# Made-up crashes under two loads

${note}

| Load | Machines at once | The judged machine went on |
|---|---|---|
| \`idle\`: nothing beside it | 1 | 2 of 2 |
| \`net\`: one connection between two more machines | 3 | 2 of 2 |

The true share for crashes like these is at least 39.8%, with 95% confidence.

The plan, the order and the seeds were public before the first crash.

In 1 round the caller heard nothing for more than 3 s. The machine was not away for longer in them.

The machine answered a caller on another server. The caller was in the same data centre.
`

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

// A transaction of psql that is open while the server crashes, in the form of tests/rounds/stock.py: what psql was asked and what it
// printed. With virtax alone psql ends, and the transaction with it.
export function session(ours: boolean): Files {
  const [pid, xid, panic] = ours ? [41, 700, 1.312] : [40, 700, 1.244]
  const asks = 'SELECT pg_backend_pid(), pg_current_xact_id(), pg_postmaster_start_time(), clock_timestamp();'
  const said: [number, string][] = [[0, 'postgres=# BEGIN;'], [0, 'BEGIN'], [0, 'postgres=# INSERT INTO sample.writes VALUES (0);'], [0.001, 'INSERT 0 1']]
  const ask = (at: number, answer?: number) => {
    said.push([at, `postgres=# ${asks}`])
    if (answer === undefined) return
    said.push([answer, ' pg_backend_pid | pg_current_xact_id |   pg_postmaster_start_time    |        clock_timestamp        '])
    said.push([answer, '----------------+--------------------+-------------------------------+-------------------------------'])
    said.push([answer, `${String(pid).padStart(15)} |${String(xid).padStart(19)} | 2026-12-23 00:00:01.234567+00 | 2026-12-23 00:00:${(answer + 2).toFixed(6).padStart(9, '0')}+00`])
    said.push([answer, '(1 row)'])
  }
  for (let i = 0; i < 12; i++) {
    if (i === 10) said.push([1, '---- the server is told to crash'])
    ask(i / 10 + 0.002, i / 10 + 0.003)
  }
  said.push([panic, `---- its console: ${panicAt(21)}`])
  ask(1.352, ours ? 3.861 : undefined)
  if (ours) {
    for (let i = 0; i < 4; i++) ask(3.9 + i / 10, 3.904 + i / 10)
    said.push([4.31, 'postgres=# COMMIT;'], [4.316, 'COMMIT'])
  } else said.push([8.102, '(ConnectionError: psql has ended)'])
  return {
    '1-panic/meta.json': meta(ours ? build : published, {}),
    '1-panic-clients/psql.txt': `What psql was asked and what it printed, in seconds since BEGIN (${note}).\n\n${said.map(([t, text]) => `${t.toFixed(3).padStart(9)}  ${text}\n`).join('')}`,
    'rounds.jsonl': jsonl([{ case: 'panic', key_scan: 'checked', verdict: ours ? 'PASS' : 'FAIL', reasons: [ours ? 'sessions_went_on' : 'psql_ended'] }, { case: 'live', key_scan: 'checked', verdict: 'PASS', reasons: ['no_crash'] }]),
  }
}

// Jobs on public computers, in the form of ./try: each one crashes a virtual server of its own. Two of a first run went on. Of a
// second run one is lost, with its files, and two have no verdict and no files.
export function jobs(): Files {
  const files: Files = {
    'README.md': `# Made-up jobs\n\n${note}\n\nThe rounds of both runs are in all-rounds.txt. Job 4 of the second one is lost. Why is not known.\n`,
    'summary.txt': `# The first run, actions/runs/1 (${note}). The computers are virtual ones, so the server is a virtual computer in one.\n`,
  }
  for (const n of [1, 3, 4]) {
    const own = n === 4 ? `lost-2-${n}` : `job-${n}`
    const [ns, boot] = [n * 1_000_000_000_000, `sample-boot-${n}`]
    const rows = count(100 * n, 3000, 5000, 7000).flatMap(({ asked, t, count }, q) => [{ ns: ns + asked * 1e6, asked: { q: q + 1 } }, { ns: ns + t! * 1e6 + 1000, answer: { q: q + 1, count, boot } }])
    files[`${own}/caller.jsonl`] = jsonl([...rows, { ns: ns + 7100 * 1e6, end: n === 4 ? 'TimeoutError: no answer' : 'time is over' }])
    files[`${own}/meta.json`] = json({ virtax: 'vx 0.1.19+sample.2, built from nothing.', processor: 'AMD EPYC, a sample', utc: '2026-12-23T00:00:00Z', crash_ns: ns + 2900 * 1e6, planted: 1, ours: { commit } })
  }
  return files
}

const fact = (id: string, value: number, n: number, unit: string, worst: number | null = null) => ({ id, value, n, unit, worst, commit })
const lines = (title: string, rows: string[], facts: object[]) => [title, note, '', ...rows, '', ...facts.map((row) => `FACT ${JSON.stringify(row)}`)].join('\n') + '\n'

// What stands beside the rounds: the count over all of them, line by line, and once more in facts.json.
// One line for each machine, as tests/rounds/cluster_sum.py writes them. A machine whose server did not crash has a line too.
const row = (n: number, how: string) => `machine ${n} on worker-${n + 1}, 60.${n} s old: ${how}`
const kept = (n: number, seconds: number) => row(n, `PASS crash_survived; confirmed 1340, on its disk 1340; marker True; silent for ${seconds.toFixed(1)} s`)
const gone = (n: number) => row(n, 'FAIL guest_restarted, machine_started_again; confirmed 1340, on its disk 0; marker True; started again after 14.1 s')
const beside = (n: number) => `machine ${n} on worker-2, whose server did not crash: PASS no_crash_continuous; waited at most 90 ms for an answer`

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
    'one-of-three/ours/summary.txt': {
      rows: [1, 2].flatMap((run) => [beside(9), kept(3, 1.2), kept(4, run === 1 ? 1.2 : 1.6), 'PASS: 3 of 3 machines went on']),
      facts: [fact('one-of-three-ours-runs', 2, 2, 'runs'), fact('one-of-three-ours-went-on', 4, 4, 'machines', 2), fact('one-of-three-ours-silent-s', 1.2, 4, 'seconds', 1.6), fact('one-of-three-ours-confirmed-before-on-disk', 5360, 5360, 'writes')],
    },
    'one-of-three/plain/summary.txt': {
      rows: [beside(9), gone(3), gone(4), 'FAIL: 1 of 3 machines went on; guest_restarted'],
      facts: [fact('one-of-three-plain-runs', 1, 1, 'runs'), fact('one-of-three-plain-went-on', 0, 2, 'machines', 0), fact('one-of-three-plain-confirmed-before-on-disk', 0, 2680, 'writes')],
    },
    'vx/again.txt': {
      rows: ['h-1    PASS        PASS        yes', 'h-2    PASS        PASS        yes'],
      facts: [fact('vx-silence-h-1', 1100, 1, 'ms without an answer'), fact('vx-silence-h-2', 1260, 1, 'ms without an answer'), fact('vx-went-on-qemu-sample', 2, 2, 'crashes of a virtual server after which the machine went on (vx 0.1.19+sample)')],
    },
    'rented/again.txt': {
      rows: ['r-1    PASS        PASS        yes', 'r-2    PASS        PASS        yes'],
      facts: [
        fact('rented-silence-r-1', 2100, 1, 'ms without an answer'), fact('rented-silence-r-2', 2300, 1, 'ms without an answer'),
        fact('rented-went-on-metal-sample', 2, 2, 'crashes of a real server after which the machine went on (vx 0.1.19+sample)'), fact('rented-confirmed-before-on-disk-metal-sample', 2180, 2180, 'writes'),
      ],
    },
    'loads/again.txt': {
      rows: played.map((_, i) => `q-${i + 1}    PASS        PASS        yes`),
      facts: [
        ...played.map(([, back], i) => fact(`loads-silence-q-${i + 1}`, back - 3000, 1, 'ms without an answer')),
        fact('loads-went-on-metal-sample', 4, 4, 'crashes of a real server after which the machine went on (vx 0.1.19+sample)'), fact('loads-confirmed-before-on-disk-metal-sample', 4360, 4360, 'writes'),
      ],
    },
    'loads/counted.txt': {
      rows: played.map(([load, back], i) => `q-${i + 1} ${load}: whole, silent for ${back - 3000} ms`),
      facts: [
        fact('loads-went-on-after-4', 4, 4, 'crashes after which the machine went on, after round 4'), fact('loads-idle-after-4', 2, 2, 'crashes with the load idle after which the machine went on'),
        fact('loads-net-after-4', 2, 2, 'crashes with the load net after which the machine went on'), fact('loads-silent-after-4', 3200, 4, 'ms, the longest, worst: the shortest', 1900),
        fact('loads-least-after-4', 39.8, 4, '% of such crashes, the lower end of the 95% interval'), fact('loads-over-three', 1, 4, 'rounds in which the caller heard nothing for more than 3 s'),
      ],
    },
    // Beside virtax alone two setups of ours were crashed, each with a part missing. They have their own counts, at the same commit.
    'rented-controls/again.txt': {
      rows: ['c-makers    FAIL        FAIL        no'],
      facts: [
        fact('rented-controls-went-on-metal-sample', 0, 2, 'crashes of a real server after which the machine went on (vx 0.1.19+sample)'), fact('rented-controls-confirmed-before-on-disk-metal-sample', 152, 769, 'writes'),
        fact('rented-controls-went-on-metal-plain', 0, 1, 'crashes of a real server after which the machine went on (vx 0.1.19)'), fact('rented-controls-confirmed-before-on-disk-metal-plain', 0, 1290, 'writes'),
      ],
    },
  }
  // The rounds after the first one are in archives, so their lines here are all that the build can count.
  const talks = (arm: string, how: string) => [1, 2].flatMap((n) => [`${n}-${arm} panic    ${how}`, `${n}-${arm} live     PASS        -`])
  sums['stock/again.txt'] = {
    rows: [...talks('ours', 'PASS        yes'), ...talks('plain', 'FAIL        no')],
    facts: [
      fact('stock-went-on-ours', 2, 2, 'crashes of a virtual server after which the open sessions of psql, redis-cli and curl went on (vx 0.1.19+sample)'),
      fact('stock-went-on-plain', 0, 2, 'crashes of a virtual server after which the open sessions of psql, redis-cli and curl went on (vx 0.1.19)'),
    ],
  }
  // The same talks over a Kubernetes, and then what that one saw.
  const watched = (arm: string, how: string) => [1, 2].map((n) => `${n}-${arm} panic    ${how}`)
  const [users, saw] = ['crashes of a virtual server after which the open sessions of psql, redis-cli and curl went on', 'orders to crash after which Kubernetes saw no change']
  sums['k3s/again.txt'] = {
    rows: [
      ...talks('ours', 'PASS        yes'), ...talks('plain', 'FAIL        no'), '', 'What Kubernetes said:', '',
      ...watched('ours', 'PASS        2/2    3/3    kubernetes_saw_nothing'), ...watched('plain', 'FAIL        0/2    0/3    nodes_changed pods_changed'),
    ],
    facts: [
      fact('k3s-went-on-ours', 2, 2, `${users} (vx 0.1.19+sample)`), fact('k3s-went-on-plain', 0, 2, `${users} (vx 0.1.19)`),
      fact('k3s-kubernetes-saw-nothing-ours', 2, 2, saw), fact('k3s-kubernetes-saw-nothing-plain', 0, 2, saw),
    ],
  }
  const judged = (run: number, job: number, says: string, after: string) => `${run} | ${job} | AMD EPYC, a sample | ${says} | ${after}`
  sums['jobs/all-rounds.txt'] = {
    rows: [
      '# run | job | processor | what the judge says | last answer, s after the crash',
      judged(1, 1, 'CARRIED ON: connection kept, value kept', '4.1'), judged(1, 3, 'CARRIED ON: connection kept, value kept', '4.1'),
      judged(2, 4, 'LOST: connection broken off, value kept', '4.1'), judged(2, 5, 'INCOMPLETE: no answer shortly before the crash', '4.0'),
      judged(2, 6, 'INCOMPLETE: the round broke off: no answer at all', '-'), judged(2, 7, 'INCOMPLETE: the round broke off: no answer at all', '-'),
    ],
    facts: [
      fact('jobs-carried-on', 2, 3, 'crashes planted on public computers of GitHub and judged, after which the machine went on'), fact('jobs-lost', 1, 3, 'crashes planted on public computers of GitHub and judged LOST'),
      fact('jobs-not-judged', 3, 6, 'rounds on public computers of GitHub that ended without a verdict'),
    ],
  }
  const alike = 'connection reset, boot id different, value gone'
  sums['jobs-plain/counted.txt'] = {
    rows: [
      `CONTROL plain virtax v0.1.20: ${alike}`, '  job-1: a new connection was answered 40.0 s after the order, and there the machine counts from 1 (it had been at 9)',
      'SILENT: no new connection to the machine was answered any more', `  plain virtax v0.1.20: ${alike}`, '2 rounds with virtax v0.1.20: 1 lost everything, 0 did not, 1 silent later',
    ],
    facts: [fact('jobs-plain-lost', 2, 2, 'crashes planted with virtax v0.1.20 alone on public computers of GitHub and judged, in which all was gone')],
  }
  // The first crash once more with another build, of which only the count is here.
  const down = [1, 2, 3].map((n) => `server ${n}: crashed after 90.0 s, came back by second_linux`)
  sums['next/all/summary.txt'] = {
    rows: [
      `next-all: 2 runs, vx 0.1.19+sample.4, built from nothing. Tests at ${commit}: 2 PASS`,
      'run 1, as planned', kept(1, 2.2), kept(2, 2.4), ...down, 'PASS: 2 of 2 machines went on', 'run 2, as planned', kept(1, 2.8), kept(2, 3.1), ...down, 'PASS: 2 of 2 machines went on',
    ],
    facts: [fact('next-all-runs', 2, 2, 'runs'), fact('next-all-went-on', 4, 4, 'machines', 2), fact('next-all-silent-s', 2.6, 4, 'seconds', 3.1), fact('next-all-confirmed-before-on-disk', 5350, 5350, 'writes')],
  }
  const files: Files = {}
  const all: Record<string, object> = {}
  for (const [path, { rows, facts }] of Object.entries(sums)) {
    files[path] = lines(path, rows, facts)
    const text = files[path]!.split('\n')
    for (const { id, ...rest } of facts) {
      all[id] = { ...rest, run: path.split('/').slice(0, -1).join('-'), sample: true, source_line: `site/tests/rounds/sample/${path}:${text.findIndex((line) => line.includes(`"${id}"`)) + 1}` }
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
  put(join(root, 'one-of-three', 'ours', '1'), part(true))
  put(join(root, 'one-of-three', 'plain', '1'), part(false))
  put(join(root, 'vx', 'h-1'), single(1))
  put(join(root, 'vx', 'h-2'), single(2, 700, 4260))
  put(join(root, 'rented', 'r-1'), rented(true))
  put(join(root, 'rented', 'r-2'), rented(true, 1000, 5300))
  put(join(root, 'rented'), { 'README.md': rentedReadme })
  put(join(root, 'rented-controls', 'c-makers'), rented(false, 1100))
  for (const [i, [, back]] of played.entries()) put(join(root, 'loads', `q-${i + 1}`), { ...rented(true, 1000 + 50 * i, back), 'word.txt': `WHOLE\n${note}\n` })
  put(join(root, 'loads'), { 'README.md': loadsReadme, 'order.txt': played.map(([load], i) => `q-${i + 1} ${i + 1} ${load} 1 1.0 0 sample\n`).join('') })
  put(join(root, 'jobs'), jobs())
  put(join(root, 'stock', '1-ours'), session(true))
  put(join(root, 'stock', '1-plain'), session(false))
  for (const n of [1, 2]) put(join(root, `plain-0.1.19-${n}`), alone())
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  makeSample(process.argv[2] ?? join(import.meta.dirname, 'sample'))
}
