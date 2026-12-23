// Turns checked run folders into public/data/<run>.json. A folder that cannot be trusted stops the build,
// and then nothing in public/data changes.
import { execFileSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { existsSync, mkdirSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync } from 'node:fs'
import { basename, join, relative } from 'node:path'
import { pathToFileURL } from 'node:url'
import { ANSWERS, kinds, steps, type Control, type Controls, type Fact, type Facts, type Kind, type Run, type RunEvent, type Step } from '../src/data/run.ts'

// The time of a panic is the time at which it was asked for, or at which its line was seen. The kernel stops a little later,
// and until then answers come: in the rounds that were recorded so far for up to 515 ms.
const ASKED_MS = 1000
// A question that waits longer than this met a silence. A machine that speaks on its own lets the caller wait for 200 ms.
const SILENT_MS = 500

export class Refused extends Error {}

type Raw = {
  id: string
  meta: Record<string, unknown>
  verdict: Record<string, unknown>
  events: { at: number; row: Record<string, unknown> }[]
  // Each question of the caller in the order of time, and its answer when one came: when, what count, on which line of ANSWERS.
  asked: { at: number; answer?: { t: number; count: number; line: number } }[]
  // The end of the recording.
  end: number
  lines: (file: string) => string[] | undefined
}

function sha256(file: string): string {
  return createHash('sha256').update(readFileSync(file)).digest('hex')
}

function parse(dir: string, name: string, text: string, at?: number): Record<string, unknown> {
  try {
    const value: unknown = JSON.parse(text)
    if (value && typeof value === 'object' && !Array.isArray(value)) return value as Record<string, unknown>
  } catch {
    // falls through to the refusal
  }
  throw new Refused(`${name}${at ? ` line ${at}` : ''} is not a JSON object`)
}

// The only place that knows how a run folder is laid out.
export function readRaw(dir: string): Raw {
  const names = existsSync(dir) && statSync(dir).isDirectory() ? readdirSync(dir) : []
  if (names.length === 0) throw new Refused('the folder is empty')
  const text = (name: string): string => {
    if (!names.includes(name)) throw new Refused(`no ${name}`)
    return readFileSync(join(dir, name), 'utf8')
  }
  const rows = (name: string) =>
    text(name).split('\n').map((line, i) => ({ line, at: i + 1 })).filter((r) => r.line.trim() !== '')

  const listed = new Map<string, string>()
  for (const r of rows('SHA256SUMS')) {
    if (r.line.startsWith('#')) continue
    const m = /^([0-9a-f]{64}) [ *](.+)$/.exec(r.line)
    if (!m) throw new Refused(`SHA256SUMS line ${r.at} is not a sum`)
    listed.set(m[2]!, m[1]!)
  }
  for (const name of names) {
    if (name === 'SHA256SUMS') continue
    if (listed.get(name) !== sha256(join(dir, name))) throw new Refused(`${name} is not the file that SHA256SUMS names`)
  }

  // The answers one by one. The caller's clock begins with its first question.
  const timed = (name: string) => rows(name).map((r) => {
    const { t_ms, count } = parse(dir, name, r.line, r.at)
    if (!whole(t_ms) || !whole(count)) throw new Refused(`${name} line ${r.at} has no time or no count`)
    return { t: t_ms, count, line: r.at }
  })
  const [questions, answers] = [timed('caller.jsonl'), timed(ANSWERS)]
  if (questions.length === 0 || answers.length === 0) throw new Refused(`${ANSWERS} holds no answer`)
  if (answers.length > questions.length) throw new Refused(`${ANSWERS} holds more answers than the caller asked for`)
  const zero = questions[0]!.t
  const asked = questions.map((question, i): Raw['asked'][number] => {
    const answer = answers[i]
    if (question.t < (questions[i - 1]?.t ?? zero)) throw new Refused(`caller.jsonl goes back in time at ${question.t - zero} ms`)
    if (!answer) return { at: question.t - zero }
    if (answer.t < (answers[i - 1]?.t ?? zero)) throw new Refused(`${ANSWERS} goes back in time at ${answer.t - zero} ms`)
    if (answer.count !== question.count || answer.t < question.t) {
      throw new Refused(`${ANSWERS} line ${answer.line} does not answer line ${question.line} of caller.jsonl`)
    }
    return { at: question.t - zero, answer: { t: answer.t - zero, count: answer.count, line: answer.line } }
  })

  // count.csv says the same once more for each tenth of a second. A tenth without a count had no answer.
  const tenths = new Map<number, Set<number>>()
  for (const { answer } of asked) {
    if (!answer) continue
    const tenth = Math.floor(answer.t / 100) * 100
    tenths.set(tenth, (tenths.get(tenth) ?? new Set()).add(answer.count))
  }
  let end = 0
  for (const r of rows('count.csv')) {
    if (r.line.startsWith('#') || /^[a-z_]+,[a-z_]+$/.test(r.line)) continue
    const m = /^(\d+),(\d*)$/.exec(r.line)
    if (!m) throw new Refused(`count.csv line ${r.at} is not "time,count"`)
    end = Number(m[1])
    const heard = tenths.get(end)
    if (m[2] === '' ? heard : !heard?.has(Number(m[2]))) throw new Refused(`count.csv line ${r.at} says something else than ${ANSWERS}`)
    tenths.delete(end)
  }
  if (tenths.size > 0) throw new Refused(`count.csv has no row for the answers at ${[...tenths.keys()][0]} ms`)

  return {
    id: basename(dir),
    meta: parse(dir, 'meta.json', text('meta.json')),
    verdict: parse(dir, 'verdict.json', text('verdict.json')),
    events: rows('events.jsonl').map((r) => ({ at: r.at, row: parse(dir, 'events.jsonl', r.line, r.at) })),
    asked,
    end,
    lines: (file) => (names.includes(file) ? readFileSync(join(dir, file), 'utf8').split('\n') : undefined),
  }
}

function whole(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= 0
}

// A control says in its own file that it must fail.
function isControl({ meta }: Raw): boolean {
  if (meta.expected !== undefined && meta.expected !== 'PASS' && meta.expected !== 'FAIL') {
    throw new Refused(`meta.json says that "${String(meta.expected)}" is expected, not PASS or FAIL`)
  }
  return meta.expected === 'FAIL'
}

type Answered = Omit<Run, 'pause_ms' | 'silences'> & { panics: number[] }

// What a run and a control have in common: they are whole, they are on the caller's clock, and each event names its source.
function answered(raw: Raw, sample: boolean, knownCommit: (commit: string) => boolean, kept: string): Answered {
  const { meta } = raw
  if (!/^[a-z0-9][a-z0-9-]*$/i.test(raw.id)) throw new Refused('the folder name cannot be a run id')
  if (meta.run_id !== raw.id) throw new Refused(`meta.json names run "${String(meta.run_id)}"`)
  if ((meta.sample === true) !== sample) {
    throw new Refused(sample ? 'it is not marked as a sample' : 'it is a sample, not a run')
  }
  if (meta.clock !== 'caller') throw new Refused(`its clock is "${String(meta.clock)}", the page needs the caller's clock`)
  const { commit, date_utc, servers, real, virtax } = meta
  if (typeof commit !== 'string' || !/^[0-9a-f]{40}$/.test(commit) || !knownCommit(commit)) {
    throw new Refused(`git does not know its commit ${String(commit)}`)
  }
  if (typeof date_utc !== 'string' || Number.isNaN(Date.parse(date_utc))) throw new Refused('meta.json has no date_utc')
  if (!whole(servers) || servers < 1) throw new Refused('meta.json has no count of servers')
  if (typeof real !== 'boolean' || typeof virtax !== 'boolean') throw new Refused('meta.json does not say real and virtax')

  const events = raw.events.map(({ at, row }): RunEvent => {
    const where = `events.jsonl line ${at}`
    if ('clock' in row && row.clock !== 'caller') throw new Refused(`a second clock, "${String(row.clock)}", in ${where}`)
    const { t_ms, server, step, count, text, file, line, kind } = row
    if (!whole(t_ms) || !whole(server) || server > servers) throw new Refused(`${where} has no time or no server`)
    if (!steps.includes(step as Step)) throw new Refused(`${where} has the unknown step "${String(step)}"`)
    if (!kinds.includes(kind as Kind)) throw new Refused(`${where} has the unknown kind "${String(kind)}"`)
    if (count !== null && !whole(count)) throw new Refused(`${where} has a count that is not a number`)
    if (typeof text !== 'string' || text === '' || typeof file !== 'string' || !whole(line)) {
      throw new Refused(`${where} does not name its source`)
    }
    if (!raw.lines(file)?.[line - 1]?.includes(text)) throw new Refused(`${file} line ${line} does not hold the text of ${where}`)
    return { t_ms, server, step: step as Step, count, text, file, line, kind: kind as Kind }
  })
  // Sorting keeps the file's order for equal times.
  events.sort((a, b) => a.t_ms - b.t_ms)
  if (events[0]?.step !== 'panic') throw new Refused('its first event is not a panic')
  const panics = events.filter((e) => e.step === 'panic').map((e) => e.t_ms)

  const answers = raw.asked.flatMap(({ answer }) => (answer ? [answer] : []))
  const samples = answers.map(({ t, count }): [number, number] => [t, count])
  const sample_lines = answers.map(({ line }) => line)
  if (samples[0]![0] > SILENT_MS) throw new Refused(`the run starts in a silence: no answer before ${samples[0]![0]} ms`)
  if (new Set(samples.map(([, count]) => count)).size < 2) throw new Refused('the count never changes')
  return { id: raw.id, commit, kept, date_utc, servers, real, virtax, clock: 'caller', events, samples, sample_lines, sample, panics }
}

// The machines run again when the caller gets the first answer after the silence. A line of the caller that says so comes
// after its last question, and a line of a server can come late too, so the answer itself is the event.
function withComebacks(run: Answered, silences: Run['silences']): RunEvent[] {
  const events = run.events.filter((e) => e.step !== 'machine_runs' || e.server > 0)
  for (const [from, to] of silences) {
    if (events.some((e) => e.step === 'machine_runs' && e.t_ms > from && e.t_ms <= to)) continue
    const at = run.samples.findIndex(([t], i) => t === to && run.samples[i - 1]?.[0] === from)
    const count = run.samples[at]![1]
    events.push({ t_ms: to, server: 0, step: 'machine_runs', count, text: `"count":${count}`, file: ANSWERS, line: run.sample_lines[at]!, kind: 'recorded' })
  }
  return events.sort((a, b) => a.t_ms - b.t_ms)
}

export function toRun(raw: Raw, sample: boolean, knownCommit: (commit: string) => boolean, kept: string): Run {
  for (const checker of ['python', 'go']) {
    if (raw.verdict[checker] !== 'PASS') throw new Refused(`the verdict of the ${checker} checker is not PASS`)
  }
  const read = answered(raw, sample, knownCommit, kept)
  const { panics, ...run } = read
  const { samples } = run
  // A silence in the middle needs a panic and a comeback (below). One at the end has no comeback at all. After the last
  // answer the recording can go on without any question.
  if (raw.asked.length > samples.length) {
    throw new Refused(`the run ends in a silence: no answer after ${samples.at(-1)![0]} ms, and the caller asked for one`)
  }
  const silences: Run['silences'] = []
  for (let i = 1; i < samples.length; i++) {
    const [t0, c0] = samples[i - 1]!
    const [t1, c1] = samples[i]!
    if (c1 < c0) throw new Refused(`the count goes back at ${t1} ms`)
    // Only a caller that waits for an answer meets a silence. At the start it takes its time before it asks again.
    if (t1 - raw.asked[i]!.at <= SILENT_MS) continue
    if (!panics.some((t) => t >= t0 - ASKED_MS && t <= t1)) {
      throw new Refused(`no answer for ${t1 - t0} ms from ${t0} ms on, without a crash`)
    }
    if (c1 !== c0 + 1) throw new Refused(`after the pause the count goes on with ${c1}, not with ${c0 + 1}`)
    silences.push([t0, t1])
  }
  if (silences.length === 0) throw new Refused('the count has no pause, so nothing shows a crash')
  const pause_ms = Math.max(...silences.map(([from, to]) => to - from))
  const said = raw.verdict.silence_ms
  if (said !== undefined && said !== null && said !== pause_ms) {
    throw new Refused(`the checkers say that the silence was ${String(said)} ms, and ${ANSWERS} says ${pause_ms} ms`)
  }

  // When another kernel answers and it is the second Linux, one step says both.
  const events = withComebacks(read, silences).filter((e) => e.step !== 'kernel_changed' || raw.meta.stage !== 'second_linux'
    || !run.events.some((other) => other.step === 'second_linux' && other.server === e.server && other.t_ms <= e.t_ms))
  return { ...run, events, silences, pause_ms }
}

// A control proves something only when it failed: both checkers say so, it was seen, and the count shows it.
export function toControl(raw: Raw, sample: boolean, knownCommit: (commit: string) => boolean, kept: string): Control {
  for (const checker of ['python', 'go']) {
    if (raw.verdict[checker] !== 'FAIL') throw new Refused(`it is a control and must fail, but the ${checker} checker says ${String(raw.verdict[checker])}`)
  }
  if (raw.meta.observed !== 'FAIL') throw new Refused(`it is a control and must fail, but meta.json says that ${String(raw.meta.observed)} was observed`)
  const { panics, ...run } = answered(raw, sample, knownCommit, kept)
  const { samples } = run
  const { end } = raw
  // The silence that begins at a panic.
  const at = samples.findIndex(([t], i) => {
    const question = raw.asked[i + 1]
    const next = samples[i + 1]?.[0] ?? end
    return question && next - question.at > SILENT_MS && panics.some((panic) => panic >= t - ASKED_MS && panic <= next)
  })
  if (at < 0) throw new Refused('it is a control and must fail, but there is no silence after its panic')
  const [from, count] = samples[at]!
  const next = samples[at + 1]
  if (next && next[1] > count) throw new Refused(`it is a control and must fail, but its count goes on with ${next[1]} after the crash`)
  const to = next?.[0] ?? end
  return { ...run, role: 'control', verdict: 'FAIL', silence: { from, to, ms: to - from, back: next?.[1] ?? null } }
}

// The names of the folders that hold a run or a control.
const prefixOf = (sample: boolean): string => (sample ? 'sample' : 'run-')

// The facts file: one entry for each run and control that the evidence page shows. It holds other measured numbers too. They
// name no folder of a run, and the page does not show them.
export function readFacts(file: string, sample: boolean, repo: string, knownCommit: (commit: string) => boolean, keptAt: (path: string) => string | null): Facts {
  if (!existsSync(file)) throw new Refused('it is not there')
  const facts = parse('', 'it', readFileSync(file, 'utf8')) as Record<string, Record<string, unknown>>
  const shown: Facts = {}
  for (const [id, fact] of Object.entries(facts)) {
    const bad = (what: string) => new Refused(`${id} ${what}`)
    if (!fact || typeof fact !== 'object') throw bad('is not an entry')
    if (typeof fact.run !== 'string') throw bad('has no run')
    if (!fact.run.startsWith(prefixOf(sample))) {
      if (/^(run|control)-/.test(id)) throw bad(`names "${fact.run}", and that is not the folder of a run`)
      continue
    }
    if ((fact.sample === true) !== sample) throw bad(sample ? 'is not marked as a sample' : 'is a sample, not a fact')
    if (!whole(fact.value) || !whole(fact.n) || fact.value > fact.n) throw bad('has no value of n')
    if (fact.worst !== null && !whole(fact.worst)) throw bad('has a worst value that is not a number')
    if (typeof fact.unit !== 'string') throw bad('has no unit')
    if (typeof fact.commit !== 'string' || !knownCommit(fact.commit)) throw bad(`has a commit that git does not know`)
    const at = typeof fact.source_line === 'string' ? /^([^:]+):(\d+)$/.exec(fact.source_line) : null
    const source = at ? join(repo, at[1]!) : ''
    if (!at || !existsSync(source) || readFileSync(source, 'utf8').split('\n').length < Number(at[2])) {
      throw bad(`points to a line that is not there: ${String(fact.source_line)}`)
    }
    const kept = keptAt(source)
    if (!kept) throw bad(`points to a file that git does not hold as it is: ${at[1]}`)
    shown[id] = { ...(fact as unknown as Fact), kept }
  }
  if (Object.keys(shown).length === 0) throw new Refused('it holds no fact of a run')
  return shown
}

// The commit that holds a file or a folder as it is now. A run names the commit of the program, and its own files come later,
// so a link to them needs this one. Null: git does not hold it, or holds something else.
export function keptIn(repo: string): (path: string) => string | null {
  return (path) => {
    const git = (...args: string[]) => execFileSync('git', args, { cwd: repo, encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] }).trim()
    try {
      if (git('status', '--porcelain', '--', path) !== '') return null
      return git('log', '-1', '--format=%H', '--', path) || null
    } catch {
      return null
    }
  }
}

function flag(args: string[], name: string, otherwise: string): string {
  const at = args.indexOf(name)
  return at >= 0 && args[at + 1] ? args[at + 1]! : otherwise
}

function main(args: string[]): number {
  const site = join(import.meta.dirname, '..')
  const sample = args.includes('--sample')
  const out = flag(args, '--out', join(site, 'public', 'data'))
  const root = sample ? flag(args, '--samples', join(site, 'tests', 'rounds')) : flag(args, '--results', join(site, '..', 'results'))
  const prefix = prefixOf(sample)
  const dirs = (existsSync(root) ? readdirSync(root) : [])
    .filter((name) => name.startsWith(prefix) && statSync(join(root, name)).isDirectory())
    .sort()
  if (dirs.length === 0) {
    console.error(`refused: no run in ${root}`)
    return 1
  }
  const knownCommit = (commit: string): boolean => {
    try {
      execFileSync('git', ['cat-file', '-e', `${commit}^{commit}`], { cwd: site, stdio: 'ignore' })
      return true
    } catch {
      return false
    }
  }

  // Folders outside the repository are for tests of this script, and a sample is never published: there the newest commit does.
  const repo = join(site, '..')
  const newest = execFileSync('git', ['rev-parse', 'HEAD'], { cwd: repo, encoding: 'utf8' }).trim()
  const keptAt = sample || relative(repo, root).startsWith('..') ? () => newest : keptIn(repo)

  const runs: Run[] = []
  const controls: Controls = {}
  for (const name of dirs) {
    try {
      const raw = readRaw(join(root, name))
      const kept = keptAt(join(root, name))
      if (!kept) throw new Refused('git does not hold the folder as it is, so no link can lead to its lines')
      if (isControl(raw)) controls[raw.id] = toControl(raw, sample, knownCommit, kept)
      else runs.push(toRun(raw, sample, knownCommit, kept))
    } catch (fault) {
      if (!(fault instanceof Refused)) throw fault
      console.error(`refused ${name}: ${fault.message}`)
      return 1
    }
  }

  if (runs.length === 0) {
    console.error(`refused: no run in ${root}, only controls`)
    return 1
  }

  const factsFile = sample ? join(root, 'sample-facts.json') : join(root, 'facts.json')
  let facts: Facts
  try {
    facts = readFacts(factsFile, sample, repo, knownCommit, keptAt)
    for (const [id, fact] of Object.entries(facts)) {
      if (fact.must_fail === true) {
        if (!controls[fact.run]) throw new Refused(`${id} names the control ${fact.run}, which is not among the controls`)
      } else if (controls[fact.run]) throw new Refused(`${id} names ${fact.run} as a run, but that is a control`)
      else {
        const run = runs.find((one) => one.id === fact.run)
        if (!run) throw new Refused(`${id} names the run ${fact.run}, which is not among the runs`)
        if (fact.worst === null || run.pause_ms > fact.worst) {
          throw new Refused(`${id} says that the longest pause was ${String(fact.worst)} ms, and its run ${run.id} has one of ${run.pause_ms} ms`)
        }
      }
    }
  } catch (fault) {
    if (!(fault instanceof Refused)) throw fault
    console.error(`refused ${basename(factsFile)}: ${fault.message}`)
    return 1
  }

  // Every folder and the facts are accepted before the first byte is written.
  mkdirSync(out, { recursive: true })
  const written = new Map(runs.map((run) => [`${run.id}.json`, JSON.stringify(run) + '\n']))
  written.set('facts.json', JSON.stringify(facts) + '\n')
  // The controls have one file together, so that no page can open one of them as a run.
  written.set('controls.json', JSON.stringify(controls) + '\n')
  for (const [name, text] of written) writeFileSync(join(out, name), text)
  for (const old of readdirSync(out)) {
    if (old.endsWith('.json') && !written.has(old)) rmSync(join(out, old))
  }
  console.log(`runs written: ${runs.length} (${runs.map((run) => run.id).join(', ')}), controls: ${Object.keys(controls).length}${sample ? ', sample data' : ''}`)
  return 0
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.exit(main(process.argv.slice(2)))
}
