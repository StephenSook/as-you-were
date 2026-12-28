// Reads one recorded round. This is the only place that knows how the folders of results/ are laid out.
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'
import type { Run, RunEvent, Side, Step } from '../src/data/run.ts'

export class Refused extends Error {}

// A question that waits longer than this met a silence. A machine that speaks on its own lets the caller wait for 200 ms.
export const SILENT_MS = 500

type Row = Record<string, unknown>
type Answer = { t: number; count: number; line: number }
type Quote = { text: string; file: string; line: number }

// What a real server wrote down of its comeback: in ms after the order to stop its other processors, when each step was done.
type Timed = 'linux' | 'told' | 'drives' | 'storage' | 'network' | 'goes'
// How long after the stop of the other processors each step was done, and the line of kept.txt that says so.
export type Comeback = { steps: Record<Timed, number>; lines: Record<Timed, number> }

// A round before it is a run or a control. All times are on its own clock, in ms.
export type Raw = {
  sample: boolean
  // The commit of the tests that recorded it, when it names one.
  commit: string | null
  version: string
  cpu: string
  date_utc: string
  servers: number
  real: boolean
  machine: { n: number; of: number }
  on_server: Run['on_server']
  // Each question of the caller in the order of time, and its answer when one came.
  asked: { at: number; answer?: Answer }[]
  answers: string
  times: 'ms' | 'ns'
  events: RunEvent[]
  // What both judges said of the machine that is shown.
  judged: { verdict: string; line: number; confirmed: number; on_disk: number | null; silence_ms: number | null }
  lost: ({ t_ms: number; broke: boolean } & Quote) | null
  again: Quote | null
  console: Run['console']
}

export function whole(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= 0
}

function object(text: string, where: string): Row {
  try {
    const value: unknown = JSON.parse(text)
    if (value && typeof value === 'object' && !Array.isArray(value)) return value as Row
  } catch {
    // falls through to the refusal
  }
  throw new Refused(`${where} is not a JSON object`)
}

class Folder {
  private dir: string

  constructor(dir: string) {
    this.dir = dir
    if (!existsSync(dir) || !statSync(dir).isDirectory()) throw new Refused('the folder is not there')
  }

  has = (name: string): boolean => existsSync(join(this.dir, name))
  folders = (name: RegExp): string[] => readdirSync(this.dir, { withFileTypes: true }).flatMap((entry) => (entry.isDirectory() && name.test(entry.name) ? [entry.name] : []))
  // The one entry of a folder that has such a name.
  one(folder: string, name: RegExp): string {
    const found = this.has(folder) ? readdirSync(join(this.dir, folder)).filter((entry) => name.test(entry)) : []
    if (found.length !== 1) throw new Refused(`${folder} has ${found.length} entries like ${String(name)}, not one`)
    return `${folder}/${found[0]}`
  }
  lines(name: string): string[] {
    if (!this.has(name)) throw new Refused(`no ${name}`)
    return readFileSync(join(this.dir, name), 'utf8').split('\n')
  }
  json = (name: string): Row => object(this.lines(name).join('\n'), name)
  rows = (name: string): { row: Row; line: number }[] =>
    this.lines(name).flatMap((text, i) => (text.trim() === '' ? [] : [{ row: object(text, `${name} line ${i + 1}`), line: i + 1 }]))
  // The words of a file as they stand there, and the line that holds them. The page shows both.
  quote(file: string, words: RegExp, line?: number): Quote {
    const all = this.lines(file)
    const i = line === undefined ? all.findIndex((text) => words.test(text)) : line - 1
    const text = words.exec(all[i] ?? '')?.[0]
    if (text === undefined) throw new Refused(`${file} does not hold ${String(words)}`)
    return { text, file, line: i + 1 }
  }
}

const has = (name: string, value: unknown): string => {
  if (typeof value !== 'string' || value === '') throw new Refused(`it does not say its ${name}`)
  return value
}
// For a pattern: the text as it is.
const literally = (text: string): string => text.replace(/[^\w-]/g, '\\$&')
const number = (name: string, value: unknown): number => {
  if (!whole(value)) throw new Refused(`it has no ${name}`)
  return value
}
// "vx 0.1.19, built from <commit>." The first half names it.
const version = (value: unknown): string => has('version', value).split(',')[0]!
const rigs: Record<string, boolean> = { metal: true, qemu: false }
const isReal = (rig: unknown): boolean => {
  const real = rigs[String(rig)]
  if (real === undefined) throw new Refused(`it ran on a "${String(rig)}", and that is neither a real nor a virtual server`)
  return real
}

// The questions and the answers of one caller: the answer on a line belongs to the question on the same line.
function talk(at: Folder, dir: string): Raw['asked'] {
  const timed = (name: string) => at.rows(`${dir}/${name}`).map(({ row, line }) => {
    if (!whole(row.t_ms) || !whole(row.count)) throw new Refused(`${name} line ${line} has no time or no count`)
    return { t: row.t_ms, count: row.count, line }
  })
  const [questions, answers] = [timed('caller.jsonl'), timed('guest.jsonl')]
  if (answers.length === 0) throw new Refused('the caller got no answer')
  if (answers.length > questions.length) throw new Refused('there are more answers than the caller asked for')
  return questions.map((question, i) => {
    const answer = answers[i]
    if (question.t < (questions[i - 1]?.t ?? 0)) throw new Refused(`caller.jsonl goes back in time at ${question.t} ms`)
    if (!answer) return { at: question.t }
    if (answer.t < (answers[i - 1]?.t ?? 0)) throw new Refused(`guest.jsonl goes back in time at ${answer.t} ms`)
    if (answer.count !== question.count || answer.t < question.t) {
      throw new Refused(`guest.jsonl line ${answer.line} does not answer line ${question.line} of caller.jsonl`)
    }
    return { at: question.t, answer }
  })
}

// What the console says from the panic on: the panic, and the first two lines of the Linux that comes after it.
function consoleOf(at: Folder, file: string, panic: string, server = 1): Raw['console'] {
  const all = at.lines(file)
  const from = all.findIndex((text) => text.trimEnd() === panic)
  if (from < 0) throw new Refused(`${file} does not hold the panic "${panic}"`)
  const lines = [{ line: from + 1, text: panic }]
  for (const wanted of [/^.*?Linux version \S+/, /^.*?ommand line:( \S+)?/]) {
    const next = all.findIndex((text, i) => i > from && wanted.test(text))
    if (next < 0) throw new Refused(`${file} does not show the Linux that came after the panic`)
    lines.push({ line: next + 1, text: wanted.exec(all[next]!)![0] })
  }
  return { server, file, lines }
}

// The word of both judges for one crash. The verdict.json in the folder of a machine was written before anybody judged.
function judgedIn(at: Folder, file: string, round?: number): Raw['judged'] {
  const rows = at.rows(file).filter(({ row }) => row.case === 'panic' && (round === undefined || row.round === round))
  if (rows.length !== 1) throw new Refused(`${file} has ${rows.length} verdicts of this crash`)
  const { row } = rows[0]!
  if (row.hits !== 1) throw new Refused(`${file} counts ${String(row.hits)} crashes in one round`)
  if (!Array.isArray(row.by_hand) || row.by_hand.length > 0) throw new Refused('somebody helped by hand')
  for (const scan of ['console_scan', 'key_scan']) if (row[scan] !== 'checked') throw new Refused(`its ${scan} is not checked`)
  return {
    verdict: String(row.verdict),
    line: rows[0]!.line,
    confirmed: number('confirmed writes', row.confirmed),
    on_disk: row.on_disk === null ? null : number('writes on the disk', row.on_disk),
    silence_ms: row.silence_ms === null ? null : number('silence', row.silence_ms),
  }
}

// How the caller's connection ended, when it did not end well: with an error, or with nobody who answers on it any more until
// a new start of the machine answers on another one.
function lostIn(at: Folder, dir: string): Raw['lost'] {
  const file = `${dir}/events.jsonl`
  const ended = /\w+Error|new_start/
  const stopped = at.rows(file).find(({ row }) => row.step === 'traffic_stopped' && ended.test(String((row.data as Row).reason)))
  if (!stopped) return null
  const quote = at.quote(file, ended, stopped.line)
  return { t_ms: number('end', stopped.row.t_ms), broke: quote.text !== 'new_start', ...quote }
}

// What both judges say of a machine that did not go on. They have two words for it, and the first one is not in every row.
function anewIn(at: Folder, file: string, line: number): Quote {
  const words = /machine_started_again/
  return at.quote(file, words.test(at.lines(file)[line - 1] ?? '') ? words : /guest_restarted/, line)
}

function madeBy(meta: Row): Pick<Raw, 'sample' | 'commit' | 'version' | 'cpu' | 'date_utc' | 'real'> {
  const by = (meta.provenance ?? {}) as Row
  return { sample: meta.sample === true, commit: has('commit', by.commit), version: version(meta.virtax), cpu: has('processor', by.cpu), date_utc: has('date', by.date_utc), real: isReal(meta.rig) }
}

// A machine runs again when its caller has the first answer after the silence.
const ran = (at: Folder, file: string, answer: Answer, server: number, more: { t_ms: number; machine?: number }): RunEvent =>
  ({ server, step: 'machine_runs', count: answer.count, ...at.quote(file, new RegExp(`"count": ?${answer.count}(?!\\d)`), answer.line), kind: 'recorded', ...more })

// The first answer after the longest wait.
export function comebackIn(asked: Raw['asked']): { from: number; answer: Answer } {
  let at = 0
  const wait = (i: number) => (i > 0 && asked[i]?.answer ? asked[i]!.answer!.t - asked[i]!.at : -1)
  for (let i = 1; i < asked.length; i++) if (wait(i) > wait(at)) at = i
  if (wait(at) <= SILENT_MS) throw new Refused('the count has no pause, so nothing shows a crash')
  return { from: asked[at - 1]!.answer!.t, answer: asked[at]!.answer! }
}

// Three servers that crash together. Every one of their machines has its own caller, and all of them were timed by one computer.
// The rule of the page: it is always the first machine that is shown.
function cluster(at: Folder): Raw {
  const told = at.json('verdict.json')
  const machines = Object.entries(told.machines as Record<string, Row>).map(([n, row]) => ({
    n: Number(n),
    server: Number(/-(\d+)$/.exec(String(row.on))?.[1]),
    start: number('start', row.start_ns),
  })).sort((a, b) => a.n - b.n)
  const first = machines[0]!
  const dir = (n: number) => `${n}-panic`
  const meta = at.json(`${dir(first.n)}/meta.json`)
  if (meta.start_ns !== first.start) throw new Refused('verdict.json and meta.json name two starts of the first machine')
  const since = (ns: unknown, what: string) => Math.floor((number(what, ns) - first.start) / 1e6)

  // For each server that has a machine, the first one on it.
  const firsts = machines.filter(({ server }, i) => machines.findIndex((other) => other.server === server) === i)
  const log = (server: number) => {
    const on = firsts.find((one) => one.server === server)
    return on && at.one(dir(on.n), /^console-\d+\.log$/)
  }

  const events: RunEvent[] = []
  const crashes = at.rows('crash.jsonl').filter(({ row }) => 'server' in row)
  crashes.forEach(({ row, line }, i) => {
    const server = i + 1
    if (row.server !== server) throw new Refused(`crash.jsonl line ${line} is not about server ${server}`)
    const panic = has('panic', row.panic)
    const own = log(server)
    // The files hold no console of a server without a machine. The line of crash.jsonl holds its panic too.
    const place = own ? { file: own, line: consoleOf(at, own, panic).lines[0]!.line } : { file: 'crash.jsonl', line }
    events.push({ t_ms: since(row.panic_seen_ns, 'panic'), server, step: 'panic', count: null, text: panic, ...place, kind: row.planted ? 'planted crash' : 'recorded' })
    if (row.back === 'second_linux') {
      events.push({ t_ms: since(row.back_ns, 'second Linux'), server, step: 'second_linux', count: null, ...at.quote('crash.jsonl', /"back": ?"second_linux"/, line), kind: 'recorded' })
    }
  })

  const asked = talk(at, dir(first.n))
  const judged = judgedIn(at, 'rounds.jsonl', first.n)
  if (judged.verdict === 'PASS') {
    if (told.verdict !== 'PASS' || told.kept !== told.of || told.of !== machines.length) {
      throw new Refused(`verdict.json says that ${String(told.kept)} of ${String(told.of)} machines went on`)
    }
    for (const { n, server, start } of firsts) {
      const { answer } = comebackIn(n === first.n ? asked : talk(at, dir(n)))
      events.push(ran(at, `${dir(n)}/guest.jsonl`, answer, server, { machine: n, t_ms: Math.floor(answer.t + (start - first.start) / 1e6) }))
    }
    // On a server without a machine nothing answers a caller. What came back there is virtax itself.
    crashes.forEach((_, i) => {
      const server = i + 1
      if (firsts.some((one) => one.server === server)) return
      const seen = (at.json('times.json').servers as Row[]).find((row) => row.server === server)
      events.push({
        t_ms: since(seen?.unit_ns, `time of virtax on server ${server}`), server, step: 'virtax_runs', count: null,
        ...at.quote('times.json', new RegExp(`"server": ?${server}, ?"unit_ns": ?\\d+`)), kind: 'recorded',
      })
    })
  }
  const lost = lostIn(at, dir(first.n))
  const own = log(first.server)!
  return {
    ...madeBy(meta), servers: crashes.length, machine: { n: first.n, of: machines.length }, on_server: null, asked, answers: `${dir(first.n)}/guest.jsonl`, times: 'ms', events, judged, lost,
    again: lost && anewIn(at, 'rounds.jsonl', judged.line),
    console: consoleOf(at, own, events.find((e) => e.server === first.server && e.step === 'panic')!.text, first.server),
  }
}

// kept.txt has the steps of the second Linux and, in a line for each server start, when its first program ran. tests/rounds/two_seconds.py
// reads the same lines for its table.
export function readComeback(dir: string): Comeback {
  const at = new Folder(dir)
  const meta = at.json(`${at.one('judged', /^\d+-panic$/)}/meta.json`)
  const kept = at.lines('kept.txt')
  const lines = {} as Comeback['lines']
  // From the line `after` on, up to `before`.
  const one = (step: Timed, words: RegExp, after = 0, before = kept.length): number => {
    const found = kept.slice(after, before).flatMap((text, i) => (words.exec(text) ? [{ ms: words.exec(text)![1]!, line: after + i + 1 }] : []))
    if (found.length !== 1) throw new Refused(`kept.txt has ${found.length} lines like ${String(words)}, not one`)
    lines[step] = found[0]!.line
    return Number(found[0]!.ms)
  }
  const from = kept.indexOf('== /run/raise/steps.txt')
  const to = kept.findIndex((text, i) => i > from && !/^ *\d+ ms /.test(text))
  const own = [from + 1, from < 0 ? 0 : to < 0 ? kept.length : to] as const
  const [boot, machine] = [has('server start', meta.server_boot_before), has('machine', (meta.after as Row | undefined)?.id)].map(literally)
  const steps = {
    linux: one('linux', new RegExp(`^\\{"boot":"${boot}".*"after_ms":(\\d+)`)),
    told: one('told', /^ *(\d+) ms the worker is told of \d+ machines?$/, ...own),
    drives: one('drives', /^ *(\d+) ms the server's own drives are there$/, ...own),
    storage: one('storage', /^ *(\d+) ms the storage server is started$/, ...own),
    network: one('network', /^ *(\d+) ms the network is there$/, ...own),
    goes: one('goes', new RegExp(`^ *(\\d+) ms .*machine ${machine} goes on$`), ...own),
  }
  const all = Object.values(steps)
  if (all.some((ms, i) => i > 0 && ms < all[i - 1]!)) throw new Refused(`the steps in kept.txt are not in their order: ${all.join(', ')} ms`)
  return { steps, lines }
}

const seen: readonly Step[] = ['second_linux', 'full_server', 'protected']

// One server that crashes, as tests/rounds/run.py records it. It is the same form with my change and with virtax alone.
function single(at: Folder): Raw {
  const dir = at.one('judged', /^\d+-panic$/)
  const meta = at.json(`${dir}/meta.json`)
  const file = `${dir}/events.jsonl`
  const asked = talk(at, dir)
  const events: RunEvent[] = []
  for (const { row, line } of at.rows(file)) {
    const [t_ms, data] = [number('time', row.t_ms), (row.data ?? {}) as Row]
    if (row.step === 'panic') {
      const log = `${dir}/${has('console', data.console)}`
      const text = has('panic', data.line)
      events.push({ t_ms: number('panic', data.seen_ms), server: 1, step: 'panic', count: null, text, file: log, line: consoleOf(at, log, text).lines[0]!.line, kind: data.planted ? 'planted crash' : 'recorded' })
    } else if (seen.includes(row.step as Step)) {
      events.push({ t_ms, server: 1, step: row.step as Step, count: null, text: String(row.step), file, line, kind: 'recorded' })
    }
  }
  const panic = events.find((e) => e.step === 'panic')
  if (!panic) throw new Refused('there is no panic in it')
  const verdicts = 'judged/rounds.jsonl'
  const judged = judgedIn(at, verdicts)
  const all = {
    ...madeBy(meta), servers: 1, machine: { n: 1, of: 1 }, asked, answers: `${dir}/guest.jsonl`, times: 'ms' as const, events, judged,
    console: consoleOf(at, panic.file, panic.text),
  }
  if (judged.verdict !== 'PASS') {
    const lost = lostIn(at, dir)
    return { ...all, on_server: null, lost, again: lost && anewIn(at, verdicts, judged.line) }
  }
  const { answer } = comebackIn(asked)
  events.push(ran(at, `${dir}/guest.jsonl`, answer, 1, { t_ms: answer.t }))
  // The steps of the comeback say how many machines were on the server.
  const steps = ['steps.txt', 'kept.txt'].find(at.has)
  if (!steps) throw new Refused('no steps.txt and no kept.txt')
  const told = at.quote(steps, /the worker is told of \d+ machines?/)
  return { ...all, on_server: { value: Number(/\d+/.exec(told.text)![0]), ...told }, lost: null, again: null }
}

// One server with virtax as its makers publish it, as tests/rounds/plain.sh records it: one file with questions and answers.
function alone(at: Folder): Raw {
  const meta = at.json('meta.json')
  const rows = at.rows('caller.jsonl')
  const start = number('start', rows[0]?.row.ns)
  const since = (ns: unknown) => Math.floor((number('time', ns) - start) / 1e6)
  const asked: Raw['asked'] = []
  let boot: unknown
  for (const { row, line } of rows) {
    const [question, answer] = [row.asked as Row | undefined, row.answer as Row | undefined]
    if (question) asked.push({ at: since(row.ns) })
    if (!answer) continue
    if (answer.q !== asked.length || asked.at(-1)!.answer) throw new Refused(`caller.jsonl line ${line} answers another question than the last one`)
    boot ??= answer.boot
    asked.at(-1)!.answer = { t: since(row.ns), count: number('count', answer.count), line }
  }
  const end = rows.at(-1)!
  const lost = /Error/.test(String(end.row.end)) ? { t_ms: since(end.row.ns), broke: true, ...at.quote('caller.jsonl', /\w+Error/, end.line) } : null
  // Afterwards somebody answers again. It is another start of the machine, and it counts from its beginning.
  const after = at.rows('after.jsonl').find(({ row }) => row.answer)
  const anew = after && (after.row.answer as Row).boot !== boot ? at.quote('after.jsonl', /"count": ?\d+/, after.line) : null
  const file = 'console-1.txt'
  const panic = at.quote(file, /^.*Kernel panic.*\S/).text
  const shown = consoleOf(at, file, panic)
  return {
    sample: meta.sample === true, commit: null, version: version(meta.virtax), cpu: has('processor', meta.processor), date_utc: has('date', meta.utc),
    real: !at.quote(file, /DMI: .*/).text.includes('QEMU'), servers: 1, machine: { n: 1, of: 1 }, on_server: null, asked, answers: 'caller.jsonl', times: 'ns',
    events: [{ t_ms: since(meta.crash_ns), server: 1, step: 'panic', count: null, text: panic, file, line: shown.lines[0]!.line, kind: meta.planted ? 'planted crash' : 'recorded', ordered: true }],
    judged: { verdict: lost && anew ? 'FAIL' : 'PASS', line: end.line, confirmed: asked.findLast((one) => one.answer)?.answer?.count ?? 0, on_disk: null, silence_ms: null },
    lost, again: anew, console: shown,
  }
}

// A run in which only some of the servers crash. The pages show the count of such a series and no film.
export type Part = Pick<Raw, 'sample' | 'commit' | 'version' | 'real' | 'servers' | 'again'> & { among: number }

export function readPart(dir: string): Part {
  const at = new Folder(dir)
  const crashes = at.rows('crash.jsonl').filter(({ row }) => 'server' in row).length
  const servers = at.rows('servers.jsonl').map(({ row }) => row.crash === true)
  const crashed = servers.filter(Boolean).length
  if (crashes !== crashed) throw new Refused(`crash.jsonl has ${crashes} crashes, and servers.jsonl ${crashed} server${crashed === 1 ? '' : 's'} that had to crash`)
  const first = Object.entries(at.json('verdict.json').machines as Record<string, Row>).flatMap(([n, row]) => (row.case === 'panic' ? [Number(n)] : [])).sort((a, b) => a - b)[0]
  if (first === undefined) throw new Refused('no machine was on a server that crashed')
  const { sample, commit, version, real } = madeBy(at.json(`${first}-panic/meta.json`))
  const judged = judgedIn(at, 'rounds.jsonl', first)
  return {
    sample, commit, version, real, servers: crashed, among: servers.length,
    again: judged.verdict === 'PASS' ? null : anewIn(at, 'rounds.jsonl', judged.line),
  }
}

// A transaction of psql that was open while the server crashed, as tests/rounds/stock.py wrote it down: on each line a time
// and the words. The page has the beginning, the last answer before the panic, the panic, what came of the next question, and the end.
export type Talk = Pick<Raw, 'sample' | 'commit' | 'version' | 'real'> & Pick<Side, 'file' | 'lines' | 'names'> & { verdict: string }

export function readTalk(dir: string): Talk {
  const at = new Folder(dir)
  const verdicts = at.rows('rounds.jsonl').filter(({ row }) => row.case === 'panic')
  if (verdicts.length !== 1) throw new Refused(`rounds.jsonl has ${verdicts.length} verdicts of this crash`)
  const { row: judged } = verdicts[0]!
  if (judged.key_scan !== 'checked') throw new Refused('its key_scan is not checked')
  const { sample, commit, version, real } = madeBy(at.json('1-panic/meta.json'))

  const file = '1-panic-clients/psql.txt'
  const all = at.lines(file).flatMap((words, i) => {
    const [, t, text] = /^ *(\d+\.\d{3}) {2}(.*)$/.exec(words) ?? []
    return t === undefined ? [] : [{ line: i + 1, t, text: text! }]
  })
  all.forEach(({ line, t }, i) => {
    if (i > 0 && Number(t) < Number(all[i - 1]!.t)) throw new Refused(`${file} goes back in time in line ${line}`)
  })
  if (all[0]?.text !== 'postgres=# BEGIN;' || all[1]?.text !== 'BEGIN') throw new Refused(`${file} does not begin with BEGIN`)
  const panic = all.findIndex(({ text }) => /^---- its console: .*Kernel panic/.test(text))
  if (panic < 0) throw new Refused(`${file} holds no Kernel panic`)

  // The numbers of the process and of the transaction, and the start of Postgres, in each answer.
  const answers = all.flatMap(({ text }, i) => {
    const [, process, transaction, start] = /^ *(\d+) \| +(\d+) \| (\S+ \S+) \|/.exec(text) ?? []
    return start === undefined ? [] : [{ i, names: [process!, transaction!], who: `${process} ${transaction} ${start}` }]
  })
  const questionOf = (i: number): number => all.findLastIndex(({ text }, q) => q < i && /^postgres=# SELECT pg_backend_pid\(\), pg_current_xact_id\(\), pg_postmaster_start_time\(\)/.test(text))
  const before = answers.findLast(({ i }) => i < panic)
  if (!before) throw new Refused(`${file} has no answer before the panic`)
  const after = answers.find(({ i }) => i > panic)
  const other = answers.find(({ who }) => who !== before.who)
  if (other) throw new Refused(`another process, transaction or start of Postgres answers in line ${all[other.i]!.line} of ${file}: ${other.who}, and not ${before.who}`)

  const end = all.length - 1
  const verdict = String(judged.verdict)
  const shown = after ? [0, 1, questionOf(before.i), before.i, panic, questionOf(after.i), after.i, end - 1, end] : [0, 1, questionOf(before.i), before.i, panic, questionOf(end), end]
  if (after ? all[end - 1]!.text !== 'postgres=# COMMIT;' || all[end]!.text !== 'COMMIT' : !/Error|ended/.test(all[end]!.text)) {
    throw new Refused(`${file} does not end with ${after ? 'COMMIT' : 'the end of psql'}`)
  }
  const lines = [...new Set(shown)].sort((a, b) => a - b).map((i) => ({
    ...all[i]!, part: i < 2 ? 'begin' as const : i < panic ? 'before' as const : i === panic ? 'panic' as const : after && i >= end - 1 ? 'end' as const : 'after' as const,
  }))
  return { sample, commit, version, real, file, lines, names: before.names, verdict }
}

// Crashes on public computers, each one a job. all-rounds.txt has a line for each round of all runs, with what the judge says.
// The files of the first run are here, and those of each lost round. What the line says is read from them once more.
// `went` is null when a round ended without a verdict. `alive` is only about a lost one: did the same machine answer after the crash?
export type JobRound = { line: number; went: boolean | null; why: string; after: string; alive: boolean }
export type Jobs = Pick<Raw, 'sample' | 'commit' | 'version' | 'real'> & { rounds: JobRound[] }

export function readJobs(dir: string): Jobs {
  const at = new Folder(dir)
  // The files of a job do not name the kind of its server.
  at.quote('summary.txt', /the server is a virtual computer/)
  const first = at.quote('summary.txt', /actions\/runs\/\d+/).text.split('/').at(-1)
  const verdicts: Record<string, boolean | null> = { 'CARRIED ON': true, LOST: false, INCOMPLETE: null }
  const metas: Row[] = []
  const left = new Set(at.folders(/^(job|lost)-/))
  const rounds = at.lines('all-rounds.txt').flatMap((text, i): JobRound[] => {
    const [, run, n, said, why, after] = /^(\d+) \| (\d+) \| [^|]+ \| ([A-Z ]+): ([^|]+?) \| (\S+)$/.exec(text) ?? []
    if (n === undefined) return []
    const went = verdicts[said!]
    if (went === undefined) throw new Refused(`all-rounds.txt line ${i + 1} says "${said}", and that is no verdict`)
    const round = { line: i + 1, went, why: why!.replace(/^the round broke off: /, ''), after: after!, alive: false }
    // A lost round has to show its files.
    if (run !== first && went !== false) return [round]
    const own = run === first ? `job-${n}` : `lost-${run}-${n}`
    left.delete(own)
    const meta = at.json(`${own}/meta.json`)
    metas.push(meta)
    const rows = at.rows(`${own}/caller.jsonl`).map(({ row }) => row)
    const answers = rows.flatMap(({ ns, answer }) => (answer ? [{ ns: number('time', ns), ...(answer as Row) } as Row & { ns: number }] : []))
    const [begin, last, crash] = [answers[0], answers.at(-1), number('crash', meta.crash_ns)]
    // The same machine answered before and after the crash, on the connection that was open all the time.
    round.alive = !!begin && begin.ns < crash && last!.ns > crash && answers.every(({ boot }) => boot === begin.boot)
    const is = round.alive && String(rows.at(-1)?.end) === 'time is over'
    if (is !== went) throw new Refused(`all-rounds.txt says "${said}" of ${own}, and its files say that the machine ${is ? 'went on' : 'did not go on with its caller'}`)
    const read = round.alive ? ((last!.ns - crash) / 1e9).toFixed(1) : after
    if (read !== after) throw new Refused(`all-rounds.txt says that the last answer of ${own} came after ${after} s, and its files say after ${read} s`)
    return [round]
  })
  if (left.size > 0) throw new Refused(`all-rounds.txt has no line for ${[...left].join(', ')}`)
  const versions = [...new Set(metas.map((meta) => version(meta.virtax)))]
  if (versions.length !== 1) throw new Refused(`the jobs are of ${versions.length > 1 ? 'more than one build' : 'no build'}: ${versions.join(', ')}`)
  const commit = has('commit', ((metas[0]!.ours ?? {}) as Row).commit)
  return { sample: metas[0]!.sample === true, commit, version: versions[0]!, real: false, rounds }
}

export function readRound(dir: string): Raw {
  const at = new Folder(dir)
  if (at.has('crash.jsonl')) return cluster(at)
  if (at.has('judged')) return single(at)
  if (at.has('start.jsonl')) return alone(at)
  throw new Refused('it is not a round in a form that this page knows')
}
