// Turns checked run folders into public/data/<run>.json. A folder that cannot be trusted stops the build,
// and then nothing in public/data changes.
import { execFileSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import { existsSync, mkdirSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync } from 'node:fs'
import { basename, join } from 'node:path'
import { pathToFileURL } from 'node:url'
import { kinds, steps, type Kind, type Run, type RunEvent, type Step } from '../src/data/run.ts'

// The caller writes one row every 100 ms. A longer hole is a silence.
const SILENCE_MS = 150

export class Refused extends Error {}

type Raw = {
  id: string
  meta: Record<string, unknown>
  verdict: Record<string, unknown>
  events: { at: number; row: Record<string, unknown> }[]
  counts: [number, number][]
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

  const counts: [number, number][] = []
  for (const r of rows('count.csv')) {
    if (r.line.startsWith('#') || /^[a-z_]+,[a-z_]+$/.test(r.line)) continue
    const m = /^(\d+),(\d*)$/.exec(r.line)
    if (!m) throw new Refused(`count.csv line ${r.at} is not "time,count"`)
    // A row without a count is a moment at which the caller got no answer.
    if (m[2] !== '') counts.push([Number(m[1]), Number(m[2])])
  }

  return {
    id: basename(dir),
    meta: parse(dir, 'meta.json', text('meta.json')),
    verdict: parse(dir, 'verdict.json', text('verdict.json')),
    events: rows('events.jsonl').map((r) => ({ at: r.at, row: parse(dir, 'events.jsonl', r.line, r.at) })),
    counts,
    lines: (file) => (names.includes(file) ? readFileSync(join(dir, file), 'utf8').split('\n') : undefined),
  }
}

function whole(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= 0
}

export function toRun(raw: Raw, sample: boolean, knownCommit: (commit: string) => boolean): Run {
  const { meta, verdict } = raw
  if (!/^[a-z0-9][a-z0-9-]*$/i.test(raw.id)) throw new Refused('the folder name cannot be a run id')
  if (meta.run_id !== raw.id) throw new Refused(`meta.json names run "${String(meta.run_id)}"`)
  if ((meta.sample === true) !== sample) {
    throw new Refused(sample ? 'it is not marked as a sample' : 'it is a sample, not a run')
  }
  for (const checker of ['python', 'go']) {
    if (verdict[checker] !== 'PASS') throw new Refused(`the verdict of the ${checker} checker is not PASS`)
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

  const samples = raw.counts
  if (new Set(samples.map(([, count]) => count)).size < 2) throw new Refused('the count never changes')
  let pause_ms = 0
  for (let i = 1; i < samples.length; i++) {
    const [t0, c0] = samples[i - 1]!
    const [t1, c1] = samples[i]!
    if (t1 <= t0) throw new Refused(`count.csv goes back in time at ${t1} ms`)
    if (c1 < c0) throw new Refused(`the count goes back at ${t1} ms`)
    if (t1 - t0 <= SILENCE_MS) continue
    if (!panics.some((t) => t >= t0 - SILENCE_MS && t <= t1)) {
      throw new Refused(`no count for ${t1 - t0} ms from ${t0} ms on, without a crash`)
    }
    if (c1 !== c0 + 1) throw new Refused(`after the pause the count goes on with ${c1}, not with ${c0 + 1}`)
    pause_ms = Math.max(pause_ms, t1 - t0)
  }
  if (pause_ms === 0) throw new Refused('the count has no pause, so nothing shows a crash')

  return { id: raw.id, commit, date_utc, servers, real, virtax, clock: 'caller', pause_ms, events, samples, sample }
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
  const prefix = sample ? 'sample' : 'run-'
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

  const runs: Run[] = []
  for (const name of dirs) {
    try {
      runs.push(toRun(readRaw(join(root, name)), sample, knownCommit))
    } catch (fault) {
      if (!(fault instanceof Refused)) throw fault
      console.error(`refused ${name}: ${fault.message}`)
      return 1
    }
  }

  // Every folder is accepted before the first byte is written.
  mkdirSync(out, { recursive: true })
  for (const run of runs) writeFileSync(join(out, `${run.id}.json`), JSON.stringify(run) + '\n')
  for (const old of readdirSync(out)) {
    if (old.endsWith('.json') && !runs.some((run) => `${run.id}.json` === old)) rmSync(join(out, old))
  }
  console.log(`runs written: ${runs.length} (${runs.map((run) => run.id).join(', ')})${sample ? ', sample data' : ''}`)
  return 0
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.exit(main(process.argv.slice(2)))
}
