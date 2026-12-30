// Turns the recorded rounds that rounds.json names into public/data/<id>.json. A round that cannot be trusted stops the build,
// and then nothing in public/data changes.
import { execFileSync, spawnSync } from 'node:child_process'
import { existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { basename, dirname, join, relative } from 'node:path'
import { pathToFileURL } from 'node:url'
import { buildIn, releaseIn } from '../src/data/release.ts'
import { type Control, type Counted, isCounted, isRun, type Loads, type Run, type Said, type Series, type Side, type Tally, type Watched } from '../src/data/run.ts'
import { type Comeback, type JobRound, type Raw, Refused, readComeback, readJobs, readPart, readRound, readTalk, SILENT_MS } from './rounds.ts'
import { recoveryIn, recoveryOf } from './recovery.ts'
import { SCALE_MS } from '../src/evidence/loads.ts'

type Fact = { value: number; n: number; worst: number | null; unit: string; commit: string; source_line: string; sample?: boolean }
type Kept = (path: string) => string | null
// One entry of rounds.json. With `table` the series is in the table only, with `text` it is the text of an open session. With
// `jobs` it was played on public computers, and need not have anything beside it. With `like` it is the crash of another entry once
// more, with another build, and with `loads` it was played under more than one load.
type Named = { ours: string } & ({ plain: string; table?: boolean; text?: boolean; jobs?: false; loads?: boolean } | { jobs: true; plain?: string; table?: undefined; text?: undefined } | { like: string; loads?: boolean } | { plain: string; watched: true })

// The results: a folder on this computer, and the path at which the repository has it.
class Results {
  private facts: Record<string, Fact>
  readonly root: string
  private docs: string
  private path: string
  private sample: boolean
  private keptAt: Kept
  private unpacked = new Map<string, string>()
  // What the person at the build should know, and what does not stop it.
  readonly notes: string[] = []

  constructor(root: string, docs: string, path: string, sample: boolean, keptAt: Kept) {
    this.root = root
    this.docs = docs
    this.path = path
    this.sample = sample
    this.keptAt = keptAt
    const file = join(root, 'facts.json')
    if (!existsSync(file)) throw new Refused(`${path}/facts.json is not there`)
    this.facts = JSON.parse(readFileSync(file, 'utf8')) as Record<string, Fact>
  }

  // A series whose large files are packed has a program of its own for them, raw.py. That holds each file against its list and writes the
  // series as it was into a new folder, and the rounds are read there. Every link leads to a file that git has as it is.
  round = (name: string): Raw => readRound(this.whole(name))
  comeback = (name: string): Comeback => readComeback(this.whole(name))

  private whole(name: string): string {
    const series = dirname(name)
    if (series === '.' || !existsSync(join(this.root, series, 'raw.py'))) return join(this.root, name)
    let at = this.unpacked.get(series)
    if (!at) {
      at = join(mkdtempSync(join(tmpdir(), 'unpacked-')), basename(series))
      this.unpacked.set(series, at)
      const made = spawnSync('python3', ['-I', join(this.root, series, 'raw.py'), 'unpack', join(this.root, series), at], { encoding: 'utf8' })
      if (made.status !== 0) throw new Refused(`raw.py cannot unpack it: ${String(made.stderr || made.error?.message).trim().split('\n').at(-1)}`)
    }
    return join(at, basename(name))
  }

  // The answers of a round are what its film is made of, and each of them is a link. When they are packed, the folder `open` of the series
  // has to have them as they are in the archive.
  open(name: string, answers: string): Pick<Run, 'open'> {
    if (existsSync(join(this.root, name, answers))) return {}
    const [folder, file] = [`${dirname(name)}/open/${basename(name)}`, basename(answers)]
    const lies = join(this.root, folder, file)
    if (!existsSync(lies)) throw new Refused(`${answers} is packed, and ${folder} does not have it, so no link can lead to its lines`)
    if (!readFileSync(lies).equals(readFileSync(join(this.whole(name), answers)))) throw new Refused(`${folder}/${file} is not the one in the archive of ${name}`)
    return { open: this.at(folder) }
  }

  // What was unpacked for this build goes with it.
  done(): void {
    for (const at of this.unpacked.values()) rmSync(dirname(at), { recursive: true, force: true })
  }

  // Words that the README of a series has to have.
  told(series: string, words: RegExp): Said {
    const said = this.saidIn(join(this.root, series, 'README.md'), `${this.path}/${series}/README.md`, words)
    if (!said) throw new Refused(`${series}/README.md does not hold ${String(words)}`)
    return said
  }

  at(name: string): { folder: string; kept: string } {
    const kept = this.keptAt(join(this.root, name))
    if (!kept) throw new Refused(`git does not hold ${name} as it is, so no link can lead to its lines`)
    return { folder: `${this.path}/${name}`, kept }
  }

  fact(id: string): Fact {
    const fact = this.facts[id]
    if (!fact) throw new Refused(`facts.json has no ${id}`)
    if ((fact.sample === true) !== this.sample) throw new Refused(`the fact ${id} is ${this.sample ? 'not ' : ''}a sample`)
    return fact
  }

  ids = (start: string): string[] => Object.keys(this.facts).filter((id) => id.startsWith(start))
  lines = (name: string): string[] => (existsSync(join(this.root, name)) ? readFileSync(join(this.root, name), 'utf8').split('\n') : [])

  // One number of a fact, and where it stands: in the line that the fact names, or else in the lines of facts.json about it.
  counted(id: string, key: 'value' | 'n' | 'worst', unit: string): Counted {
    const value = this.fact(id)[key]
    if (typeof value !== 'number') throw new Refused(`${id} has no ${key}`)
    const holds = new RegExp(`"${key}": ?${String(value).replace('.', '\\.')}(\\.0)?(?![\\d.])`)
    const [source, at] = String(this.fact(id).source_line).split(':') as [string, string]
    if (!source.startsWith(`${this.path}/`)) throw new Refused(`${id} points outside the results: ${source}`)
    const named = source.slice(this.path.length + 1)
    const line = this.lines(named)[Number(at) - 1]
    if (line === undefined) throw new Refused(`${id} points to ${source}:${at}, and there is no such line`)
    if (holds.test(line)) return { value, unit, path: source, line: Number(at), to: Number(at), kept: this.at(named).kept }
    const own = this.lines('facts.json')
    const from = own.findIndex((text) => text.includes(`"${id}": {`))
    const to = own.findIndex((text, i) => i > from && /^\s*\}/.test(text))
    if (from < 0 || !own.slice(from, to).some((text) => holds.test(text))) throw new Refused(`no line holds the ${key} of ${id}`)
    return { value, unit, path: `${this.path}/facts.json`, line: from + 1, to: to + 1, kept: this.at('facts.json').kept }
  }

  // The files of a round do not name the server that did not crash. The description of the test does, and without it the page
  // may not say so.
  storage(): Said {
    const [name, words] = ['CLUSTER-TEST.md', /fourth server, with the pool, stays up/]
    const said = this.saidIn(join(this.docs, name), `docs/${name}`, words)
    if (!said) throw new Refused(`docs/${name} does not say that a fourth server with the pool stays up`)
    return said
  }

  // The commit of the build that is handed in, as its own rounds have it.
  handedIn(): string | undefined {
    return this.facts['rented-11-rounds-held']?.commit ?? undefined
  }

  // Which build is the 100-round build. A round only knows its own.
  release(): string {
    const file = join(this.docs, 'LIMITS.md')
    const release = existsSync(file) ? releaseIn(readFileSync(file, 'utf8')) : undefined
    if (!release) throw new Refused('docs/LIMITS.md does not say which build is the 100-round build')
    return release
  }

  // Nor do they say from where the caller asked. The description of a series on a real server does, and else the page says nothing of it.
  caller(name: string): Said | null {
    const file = `${name.split('/')[0]!}/README.md`
    const own = this.lines(file).join('\n')
    const said = /caller on another server/.test(own) ? this.saidIn(join(this.root, file), `${this.path}/${file}`, /in the same data centre/) : null
    if (!said) this.notes.push(`${this.path}/${file} does not say where the caller was, so the page does not say it either`)
    return said
  }

  // The plan of the controls says when nothing but the build is another one. The caller is on the other server, with the same judges.
  same(name: string): Said | null {
    const file = `${name.split('/')[0]!}/before.md`
    return this.saidIn(join(this.root, file), `${this.path}/${file}`, /on the server only the build is another one/)
  }

  // Why a round was lost, when the description of the series says that this is not known.
  unknown(name: string): Said | null {
    const file = `${name}/README.md`
    return this.saidIn(join(this.root, file), `${this.path}/${file}`, /Why is not known/)
  }

  private saidIn(file: string, path: string, words: RegExp): Said | null {
    const lines = existsSync(file) ? readFileSync(file, 'utf8').split('\n') : []
    const line = lines.findIndex((text) => words.test(text))
    if (line < 0) return null
    const kept = this.keptAt(file)
    if (!kept) throw new Refused(`git does not hold ${path} as it is, so no link can lead to its lines`)
    return { text: words.exec(lines[line]!)![0], path, line: line + 1, kept }
  }

  // What a row says, in its own words.
  words(file: string, line: number, words: RegExp): { holds: string; file: string; line: number } {
    const holds = words.exec(this.lines(file)[line - 1] ?? '')?.[0]
    if (holds === undefined) throw new Refused(`${file} line ${line} does not hold ${String(words)}`)
    return { holds, file, line }
  }

  // The one count whose line stands in this file.
  countIn(file: string, ends: RegExp): string {
    const [id, ...more] = Object.keys(this.facts).filter((one) => ends.test(one) && this.facts[one]!.source_line.startsWith(`${this.path}/${file}:`))
    if (!id || more.length > 0) throw new Refused(`facts.json has ${more.length + (id ? 1 : 0)} counts from ${file}, not one`)
    return id
  }

  // The folders of a series: they differ in the number at the end. One without a number is a series of its own.
  series(name: string): string[] {
    const [parent, own] = [dirname(name), basename(name)]
    if (!/\d$/.test(own)) return [name]
    const like = new RegExp(`^${own.replace(/\d+$/, '').replaceAll('.', '\\.')}\\d+$`)
    return readdirSync(join(this.root, parent)).filter((other) => like.test(other)).sort().map((other) => (parent === '.' ? other : `${parent}/${other}`))
  }
}

// One silence of a caller as a row of a file has it: in the unit and in the words of that row.
type Silence = { ms: number; text: string; holds: string; round?: string; file: string; line: number }

const same = (id: string, fact: number[], own: number[]): void => {
  if (fact.join() !== own.join()) throw new Refused(`${id} says ${fact.join(' of ')}, and the rounds themselves say ${own.join(' of ')}`)
}

// Only a write that was confirmed before the crash can be lost by it.
const writesOf = (results: Results, id: string): NonNullable<Run['writes']> =>
  ({ kept: results.counted(id, 'value', 'writes'), of: results.counted(id, 'n', 'writes') })

// How many went on in all rounds of the series, which the round that is shown is the first of. The facts say it, and it is
// counted here once more from what lies beside them. `silences` has one row for each machine that went on.
type Overall = Pick<Run, 'rounds' | 'went_on' | 'of' | 'writes'> & { silences: Silence[] }

// Several servers in one cluster: the series has a summary with a line for each machine. One whose server did not crash is not counted.
function overCluster(results: Results, name: string, commit: string | null): Overall {
  const folder = dirname(name)
  const series = folder.replaceAll('/', '-')
  const summary = `${folder}/summary.txt`
  const silences: Silence[] = []
  const went: boolean[] = []
  results.lines(summary).forEach((text, i) => {
    const verdict = /^machine \d+ on worker-\d+\b(?!.*whose server did not crash)[^:]*: (PASS|FAIL) /.exec(text)?.[1]
    if (!verdict) return
    went.push(verdict === 'PASS')
    const silent = /silent for (\d+(?:\.\d+)?) s\b/.exec(text)
    if (silent) silences.push({ ms: Math.round(Number(silent[1]) * 1000), text: `about ${silent[1]} s`, holds: silent[0], file: summary, line: i + 1 })
  })
  const id = `${series}-went-on`
  const fact = results.fact(id)
  same(id, [fact.value, fact.n], [went.filter(Boolean).length, went.length])
  if (fact.commit !== commit) throw new Refused(`${id} is about the commit ${fact.commit}, and the round about ${String(commit)}`)
  if (silences.length > 0) same(`${series}-silent-s`, [results.fact(`${series}-silent-s`).worst ?? NaN], [Math.max(...silences.map(({ ms }) => ms)) / 1000])
  return {
    rounds: results.counted(`${series}-runs`, 'value', 'rounds'), went_on: results.counted(id, 'value', 'machines'), of: results.counted(id, 'n', 'machines'),
    writes: writesOf(results, `${series}-confirmed-before-on-disk`),
    silences,
  }
}

// One server: each round has its own folder.
function overSingle(results: Results, name: string, raw: Raw): Overall {
  const all = results.series(name)
  const judged = all.map((other) => results.round(other).judged)
  const went = judged.map(({ verdict }) => verdict === 'PASS')
  const own = [went.filter(Boolean).length, all.length]
  if (raw.commit === null) {
    // This fact counts the machines that were lost.
    const id = `counted-${basename(name).replace(/-\d+$/, '')}`
    const fact = results.fact(id)
    same(id, [fact.n - fact.value, fact.n], own)
    const of = results.counted(id, 'n', 'rounds')
    return { rounds: of, went_on: { ...results.counted(id, 'value', 'rounds'), value: fact.n - fact.value }, of, writes: null, silences: [] }
  }
  const series = name.split('/')[0]!
  const [id, ...more] = results.ids(`${series}-went-on-`).filter((one) => {
    const { unit, commit } = results.fact(one)
    return unit.includes(`(${raw.version})`) && commit === raw.commit
  })
  if (!id || more.length > 0) throw new Refused(`facts.json has ${more.length + (id ? 1 : 0)} counts of the rounds with ${raw.version} at the commit ${raw.commit}, not one`)
  const fact = results.fact(id)
  same(id, [fact.value, fact.n], own)
  const of = results.counted(id, 'n', 'rounds')
  // Where the machine did not go on, the judges measured how long the caller had waited for nothing.
  const silences = judged.flatMap(({ verdict, silence_ms: ms, line }, i): Silence[] => {
    if (ms === null || verdict !== 'PASS') return []
    const about = `${series}-silence-${basename(all[i]!)}`
    same(about, [results.fact(about).value], [ms])
    return [{ ms, text: `${ms.toLocaleString('en-US')} ms`, ...results.words(`${all[i]!}/judged/rounds.jsonl`, line, /"silence_ms": ?\d+/) }]
  })
  silences.push(...besideJudged(results, series))
  // Nobody has to have counted the writes. Then the page says that they are not counted. Both counts of the same rounds have the
  // same end of their names.
  const writes = results.ids(id.replace('-went-on-', '-confirmed-before-on-disk-')).find((one) => one.endsWith(id.split('-went-on-')[1]!) && results.fact(one).commit === raw.commit)
  return { rounds: of, went_on: results.counted(id, 'value', 'rounds'), of, writes: writes ? writesOf(results, writes) : null, silences }
}

// The caller of the machine that is judged is not the only one. Another one asked a third machine, which nobody counts, over one old
// connection, and can have waited longer. A series that took its time has it in a list, beside the wait of the judged machine.
function besideJudged(results: Results, series: string): Silence[] {
  const file = `${series}/longest-wait.txt`
  const waits = results.lines(file).flatMap((text, i): Silence[] => {
    const [, round, holds] = /^(\S+) +\d[\d,]* +(\d[\d,]*)$/.exec(text) ?? []
    return holds ? [{ ms: Number(holds.replaceAll(',', '')), text: `${holds} ms`, holds, round, file, line: i + 1 }] : []
  })
  if (results.lines(file).length === 0) return []
  const id = `${series}-longest-wait-third`
  const fact = results.fact(id)
  same(id, [fact.value, fact.n], [Math.max(...waits.map(({ ms }) => ms)), waits.length])
  return waits
}

// On virtax alone the old connection of the caller is lost, and a new one has an answer once the machine is there anew.
function anewOver(results: Results, name: string): Control['anew'] {
  const waits = results.series(name).flatMap((other): Silence[] => {
    const file = `${other}/judged/rounds.jsonl`
    const rows = results.lines(file).flatMap((text, i) => (/"case": ?"panic"/.test(text) ? [{ text, line: i + 1 }] : []))
    return rows.flatMap(({ text, line }) => {
      const ms = Number(/"new_connection_ms": ?(\d+)/.exec(text)?.[1])
      return ms && /"connection_(reset|closed)"/.test(text) ? [{ ms, text: `${ms.toLocaleString('en-US')} ms`, ...results.words(file, line, /"new_connection_ms": ?\d+/) }] : []
    })
  })
  if (waits.length === 0 || waits.length !== results.series(name).length) return null
  return { least: placed(results, waits.reduce((a, b) => (b.ms < a.ms ? b : a))), most: longestOf(results, waits) }
}

const overall = (results: Results, name: string, raw: Raw): Overall =>
  raw.machine.of > 1 ? overCluster(results, name, raw.commit) : overSingle(results, name, raw)

// The longest wait of a caller in all rounds. Some rows have it in ms, and some in seconds, rounded to a tenth. The page says it
// in the unit of the row, for ms made into seconds can be less than the wait was. So can the seconds of a row: "about".
function longestOf(results: Results, silences: Silence[]): Run['longest'] {
  if (silences.length === 0) throw new Refused('no silence stands in the rows of the series')
  return placed(results, silences.reduce((a, b) => (b.ms > a.ms ? b : a)))
}

function placed(results: Results, { ms, text, holds, round, file, line }: Silence): Run['longest'] {
  const { folder: path, kept } = results.at(file)
  return { ms, text, holds, ...(round ? { round } : {}), path, line, to: line, kept }
}

const refuseOther = (sample: boolean, is: boolean): void => {
  if (is !== sample) throw new Refused(sample ? 'it is not marked as a sample' : 'it is a sample, and not recorded')
}
// A control is virtax as its makers publish it, and nothing of it went on.
const refuseUnpublished = (version: string): void => {
  if (!/^vx \d+\.\d+\.\d+$/.test(version)) throw new Refused(`"${version}" is not a published virtax`)
}
const refuseKept = ({ went_on }: Pick<Run, 'went_on'>): void => {
  if (went_on.value !== 0) throw new Refused(`on virtax alone every machine must be lost, but ${went_on.value} went on`)
}

// What a run and a control have in common.
function common(raw: Raw, sample: boolean) {
  refuseOther(sample, raw.sample)
  const events = [...raw.events].sort((a, b) => a.t_ms - b.t_ms)
  if (events[0]?.step !== 'panic') throw new Refused('its first event is not a panic')
  const answers = raw.asked.flatMap(({ answer }) => (answer ? [answer] : []))
  const samples = answers.map(({ t, count }): [number, number] => [t, count])
  if (samples[0]![0] > SILENT_MS) throw new Refused(`the run starts in a silence: no answer before ${samples[0]![0]} ms`)
  if (new Set(samples.map(([, count]) => count)).size < 2) throw new Refused('the count never changes')
  const { version, cpu, date_utc, servers, real, machine, on_server } = raw
  return { version, cpu, date_utc, servers, real, machine, on_server, events, samples, sample_lines: answers.map(({ line }) => line), answers: raw.answers, times: raw.times, console: raw.console, sample }
}

function toRun(id: string, name: string, results: Results, sample: boolean, plain: Control, underLoads: boolean): Run {
  const raw = results.round(name)
  const run = common(raw, sample)
  const { samples } = run
  const { judged } = raw
  if (judged.verdict !== 'PASS') throw new Refused(`the judges say ${judged.verdict}, not PASS`)
  // A silence in the middle has a comeback. One at the end has none. After the last answer the recording can go on without
  // any question.
  if (raw.asked.length > samples.length) throw new Refused(`the run ends in a silence: no answer after ${samples.at(-1)![0]} ms, and the caller asked for one`)
  const silences: Run['silences'] = []
  for (let i = 1; i < samples.length; i++) {
    const [[t0, c0], [t1, c1]] = [samples[i - 1]!, samples[i]!]
    if (c1 < c0) throw new Refused(`the count goes back at ${t1} ms`)
    // Only a caller that waits for an answer meets a silence. One that takes its time before it asks again does not.
    if (t1 - raw.asked[i]!.at <= SILENT_MS) continue
    if (t1 < run.events[0]!.t_ms) throw new Refused(`no answer for ${t1 - t0} ms from ${t0} ms on, before the crash`)
    if (c1 !== c0 + 1) throw new Refused(`after the pause the count goes on with ${c1}, not with ${c0 + 1}`)
    silences.push([t0, t1])
  }
  const pause_ms = Math.max(...silences.map(([from, to]) => to - from))
  const back = silences.find(([from, to]) => to - from === pause_ms)![1]
  const more = silences.find(([from]) => from === back)
  const then_ms = more ? more[1] - more[0] : null
  if (judged.silence_ms !== pause_ms) throw new Refused(`the judges say that the silence was ${String(judged.silence_ms)} ms, and the answers say ${pause_ms} ms`)
  if (judged.confirmed !== samples.at(-1)![1]) throw new Refused(`the judges count ${judged.confirmed} confirmed writes, and the last answer is ${samples.at(-1)![1]}`)
  if (judged.on_disk !== judged.confirmed) throw new Refused(`${String(judged.on_disk)} of ${judged.confirmed} confirmed writes are on the disk`)

  const { silences: waits, ...counts } = overall(results, name, raw)
  const longest = longestOf(results, waits)
  const other = waits.find(({ round }) => round === basename(name))
  // A row in seconds is rounded.
  if (pause_ms > longest.ms + 50) throw new Refused(`the longest silence of all is ${longest.ms} ms, and the one that is shown is ${pause_ms} ms`)
  if (run.real !== plain.real) throw new Refused(`it is a ${run.real ? 'real' : 'virtual'} server, and the one of virtax alone a ${plain.real ? 'real' : 'virtual'} one`)
  let recovery: Run['recovery']
  if (run.real && !sample) {
    const [file, hole] = [`${dirname(name)}/two-seconds.txt`, silences.find(([a, b]) => b - a === pause_ms)!]
    // A long series has no table of it. There the round itself says what its server wrote down.
    if (underLoads) recovery = recoveryIn(results.comeback(name), hole)
    else {
      recovery = recoveryOf(results.lines(file), name, raw.commit, hole)
      results.at(file)
    }
  }
  // Where no fact names the build that is handed in, the 100-round build is the last one.
  const [build, handed, release] = [buildIn(run), results.handedIn(), results.release()]
  const earlier = !sample && !(handed ? handed.startsWith(build) : build.startsWith(release))
  return { id, earlier, storage: run.servers > 1 ? results.storage() : null, caller: run.real ? results.caller(name) : null, ...results.at(name), ...run, ...results.open(name, raw.answers), pause_ms, silences, then_ms, recovery, ...counts, ...(underLoads ? overLoads(results, name, waits, counts.of.value) : {}), longest, third: other ? placed(results, other) : null, plain }
}

function toControl(name: string, results: Results, sample: boolean): Control {
  const raw = readRound(join(results.root, name))
  const control = common(raw, sample)
  refuseUnpublished(raw.version)
  const last = control.samples.at(-1)![0]
  // The caller asked once more, and the answer to that never came.
  const waits = raw.asked.length === control.samples.length + 1
  if (raw.judged.verdict !== 'FAIL' || !waits || !raw.lost || !raw.again) {
    throw new Refused(`on virtax alone the machine must be lost, but the judges say ${raw.judged.verdict}, and the last answer came at ${last} ms`)
  }
  const { silences: _, ...counts } = overall(results, name, raw)
  refuseKept(counts)
  const anew = raw.machine.of === 1 && raw.commit !== null ? anewOver(results, name) : null
  return { role: 'control', ...results.at(name), ...control, ...counts, lost: raw.lost, again: raw.again, anew, same: raw.real ? results.same(name) : null }
}

// One side of a series that only the table shows.
type Part = { count: Omit<Tally, 'id' | 'longest' | 'plain'>; again: Control['again'] | null; silences: Silence[] }

function toPart(name: string, results: Results, sample: boolean): Part {
  const { sample: is, commit, version, real, servers, among, again } = readPart(join(results.root, name))
  refuseOther(sample, is)
  const { silences, ...counts } = overCluster(results, name, commit)
  return { count: { ...results.at(name), version, real, servers, among, sample, ...counts }, again, silences }
}

function toTally(id: string, ours: Part, { count, again }: Part, results: Results): Tally {
  refuseUnpublished(count.version)
  refuseKept(count)
  if (!again) throw new Refused('on virtax alone the machine must be lost, but the judges say PASS')
  if (ours.count.servers !== count.servers || ours.count.among !== count.among) throw new Refused(`it is not the same crash as in ${ours.count.folder}`)
  return { id, ...ours.count, longest: longestOf(results, ours.silences), plain: { role: 'control', ...count, again } }
}

// One side of the open transaction. How often it was done, and how often the sessions went on, is in the facts. It is counted once
// more from the lines beside the rounds, because the rounds after the first one are in archives.
function toSide(name: string, results: Results, sample: boolean, ours: boolean): Side {
  const { sample: is, commit, version, real, file, lines, names, verdict } = readTalk(join(results.root, name))
  refuseOther(sample, is)
  if (ours && verdict !== 'PASS') throw new Refused(`the judges say ${verdict}, not PASS`)
  if (!ours) refuseUnpublished(version)
  if (!ours && (verdict !== 'FAIL' || lines.some(({ part }) => part === 'end'))) throw new Refused('on virtax alone the transaction must be lost, but it went on')
  const [folder, arm] = [dirname(name), basename(name).replace(/^\d+-/, '')]
  const id = `${folder.replaceAll('/', '-')}-went-on-${arm}`
  const fact = results.fact(id)
  if (!fact.unit.includes(`(${version})`) || fact.commit !== commit) throw new Refused(`${id} is not about ${version} at the commit ${String(commit)}`)
  const went = results.lines(`${folder}/again.txt`).flatMap((text) => {
    const [, of, how] = /^\d+-(\S+) panic +(PASS|FAIL) /.exec(text) ?? []
    return of === arm ? [how === 'PASS'] : []
  })
  same(id, [fact.value, fact.n], [went.filter(Boolean).length, went.length])
  const side = { ...results.at(name), version, real, file, lines, names, sample, went_on: results.counted(id, 'value', 'rounds'), of: results.counted(id, 'n', 'rounds') }
  if (!ours) refuseKept(side)
  return side
}

// One side of the crashes under a Kubernetes. again.txt has two parts with a line for each round: what the sessions of the users say,
// and what Kubernetes said, with how many of the nodes and of the containers are still the same ones.
function toWatch(name: string, results: Results, sample: boolean, ours: boolean): Omit<Watched, 'id' | 'plain'> {
  const [folder, arm] = [dirname(name), basename(name).replace(/^\d+-/, '')]
  const [sessions, seen] = [`${folder}-went-on-${arm}`, `${folder}-kubernetes-saw-nothing-${arm}`]
  const version = /^crashes of a virtual server .*\((vx \S+)\)$/.exec(results.fact(sessions).unit)?.[1]
  if (!version) throw new Refused(`${sessions} does not say that a virtual server crashed, and with which virtax`)
  if (!ours) refuseUnpublished(version)
  if (results.fact(seen).commit !== results.fact(sessions).commit) throw new Refused(`${seen} and ${sessions} are about two commits`)
  const lines = results.lines(`${folder}/again.txt`)
  const parted = lines.findIndex((text) => text.startsWith('What Kubernetes said'))
  if (parted < 0) throw new Refused(`${folder}/again.txt does not have what Kubernetes said`)
  const rounds = (some: string[]): { pass: boolean; rest: string }[] => some.flatMap((text) => {
    const [, of, how, rest] = /^\d+-(\S+) panic +(PASS|FAIL) +(.*)$/.exec(text) ?? []
    return of === arm ? [{ pass: how === 'PASS', rest: rest! }] : []
  })
  const [went, unchanged] = [rounds(lines.slice(0, parted)), rounds(lines.slice(parted))]
  for (const [id, some] of [[sessions, went], [seen, unchanged]] as const) same(id, [results.fact(id).value, results.fact(id).n], [some.filter(({ pass }) => pass).length, some.length])
  if (went.length !== unchanged.length) throw new Refused(`${folder}/again.txt has ${went.length} rounds in one part and ${unchanged.length} in the other`)
  // The page says that nothing changed with my build, and that with virtax alone each container was started again.
  for (const { pass, rest } of unchanged) {
    const [, nodes, allNodes, pods, allPods] = /^(\d+)\/(\d+) +(\d+)\/(\d+) /.exec(rest) ?? []
    if (!allPods || pass !== (nodes === allNodes && pods === allPods)) throw new Refused(`${folder}/again.txt does not agree with itself about the nodes and pods of ${arm}: ${rest}`)
    if (!ours && (nodes !== '0' || pods !== '0')) throw new Refused(`on virtax alone every node and every container must be another one, but ${nodes} and ${pods} are the same`)
  }
  const side = { ...results.at(name), version, sample, went_on: results.counted(sessions, 'value', 'crashes'), of: results.counted(sessions, 'n', 'crashes'), unchanged: results.counted(seen, 'value', 'crashes') }
  if (!ours) refuseKept(side)
  return side
}

// Rounds that were jobs on public computers. No page has a film of them, and nobody measured a wait there.
function toJobs(id: string, name: string, plain: string | undefined, results: Results, sample: boolean): Tally {
  const { sample: is, commit, version, real, rounds } = readJobs(join(results.root, name))
  refuseOther(sample, is)
  const list = `${name}/all-rounds.txt`
  const [went, lost, open] = [true, false, null].map((how) => rounds.filter((one) => one.went === how)) as [JobRound[], JobRound[], JobRound[]]
  const judged = went.length + lost.length
  // The count in the facts whose name ends so, held against the lines of the list.
  const held = (ends: RegExp, value: number, n: number): string => {
    const counted = results.countIn(list, ends)
    const fact = results.fact(counted)
    if (fact.commit !== commit) throw new Refused(`${counted} is about the commit ${fact.commit}, and the jobs about ${String(commit)}`)
    same(counted, [fact.value, fact.n], [value, n])
    return counted
  }
  held(/-lost$/, lost.length, judged)
  const [counted, unjudged] = [held(/-(carried|went)-on$/, went.length, judged), held(/-not-judged$/, open.length, rounds.length)]
  const of = results.counted(counted, 'n', 'rounds')
  const { folder: path, kept } = results.at(list)
  const said = ({ line, why }: JobRound): Said => ({ text: why, path, line, kept })
  const reasons = [...new Set(open.map(({ why }) => why))].map((why) => open.filter((one) => one.why === why)).sort((a, b) => b.length - a.length)
  return {
    id, ...results.at(name), version, real, servers: 1, sample, rounds: of, went_on: results.counted(counted, 'value', 'rounds'), of, writes: null, longest: null,
    plain: plain === undefined ? null : toJobsAlone(plain, results, sample),
    jobs: {
      place: { ...said(rounds[0]!), line: of.line, text: results.words(list, of.line, /public computers of GitHub/).holds },
      lost: lost.map((one) => ({ ...said(one), after: one.after, alive: one.alive })), cause: lost.length > 0 ? results.unknown(name) : null,
      unjudged: { ...results.counted(unjudged, 'value', 'rounds'), why: reasons.map((some) => ({ ...said(some[0]!), times: some.length })) },
    },
  }
}

// The same crash there with virtax alone. counted.txt has what ./try says of each round, and the count.
function toJobsAlone(name: string, results: Results, sample: boolean): NonNullable<Tally['plain']> {
  const list = `${name}/counted.txt`
  const lines = results.lines(list)
  const [, judged, release] = lines.map((text) => /^(\d+) rounds with virtax v(\S+): /.exec(text)).find(Boolean) ?? []
  if (!judged) throw new Refused(`${list} does not say how many rounds were judged`)
  refuseUnpublished(`vx ${release}`)
  const verdicts = lines.flatMap((text) => /^(?:CONTROL| ) *plain virtax v(\S+): connection \S+, boot id (\S+), value (\S+)$/.exec(text)?.slice(1).join(' ') ?? [])
  const gone = verdicts.filter((one) => one === `${release} different gone`)
  const id = results.countIn(list, /-lost$/)
  const fact = results.fact(id)
  same(id, [fact.value, fact.n], [gone.length, Number(judged)])
  if (gone.length !== verdicts.length || fact.value !== fact.n) throw new Refused(`on virtax alone every machine must be lost, and ${list} has ${gone.length} of ${verdicts.length}`)
  const [of, from] = [results.counted(id, 'n', 'rounds'), /there the machine counts from 1\b/]
  const { holds: text, line } = results.words(list, lines.findIndex((one) => from.test(one)) + 1, from)
  return { role: 'control', ...results.at(name), version: `vx ${release}`, servers: 1, real: false, sample, rounds: of, went_on: { ...results.counted(id, 'value', 'rounds'), value: 0 }, of, writes: null, again: { text, file: 'counted.txt', line } }
}

// A long series has a program of its own that counted it, from the words of each round. The page has that count, and it is held here against
// the word of the judges in each round. Its loads are those of the README.
function overLoads(results: Results, name: string, silences: Silence[], of: number): Pick<Tally, 'rounds' | 'went_on' | 'of'> & { loads: Loads } {
  const series = name.split('/')[0]!
  const rounds = results.series(name).map((one) => basename(one))
  const counted = results.lines(`${series}/counted.txt`).flatMap((text) => {
    const [, round, load, ms] = /^(\S+) (\w+): whole, silent for (\d+) ms$/.exec(text) ?? []
    return ms === undefined ? [] : [{ round: round!, load: load!, ms: Number(ms) }]
  })
  // The plan from before the first crash: a line for each round with its seed and its load.
  const ordered = new Map(results.lines(`${series}/order.txt`).map((text) => text.split(' ')).map(([round, , load]) => [round!, load]))
  const waits = new Map(silences.map(({ ms, file }) => [file.split('/')[1]!, ms]))
  if (counted.map(({ round }) => round).join() !== rounds.join() || rounds.length !== of) throw new Refused(`${series}/counted.txt does not have each of the ${of} rounds as a whole one`)
  for (const { round, load, ms } of counted) {
    if (waits.get(round) !== ms) throw new Refused(`${series}/counted.txt says that the caller of ${round} waited ${ms} ms, and the judges say ${String(waits.get(round))} ms`)
    if (ordered.get(round) !== load) throw new Refused(`${series}/counted.txt has ${round} under the load ${load}, and the plan says ${String(ordered.get(round))}`)
    const [own] = results.lines(`${series}/${round}/word.txt`)
    if (own !== 'WHOLE') throw new Refused(`${series}/counted.txt calls ${round} whole, and the round itself says ${String(own)}`)
  }
  const all = counted.map(({ ms }) => ms)
  const about = (what: string): string => `${series}-${what}-after-${of}`
  const share = (id: string, own: number): Pick<Tally, 'went_on' | 'of'> => {
    same(id, [results.fact(id).value, results.fact(id).n], [own, own])
    return { went_on: results.counted(id, 'value', 'crashes'), of: results.counted(id, 'n', 'crashes') }
  }
  same(about('silent'), [results.fact(about('silent')).worst ?? NaN, results.fact(about('silent')).value], [Math.min(...all), Math.max(...all)])
  same(`${series}-over-three`, [results.fact(`${series}-over-three`).value], [all.filter((ms) => ms > 3000).length])
  if (Math.max(...all) > SCALE_MS) throw new Refused(`the drawing ends at ${SCALE_MS} ms, and one caller waited longer`)
  // In the order of the README.
  const names = results.lines(`${series}/README.md`).flatMap((text) => /^\| `(\w+)`: /.exec(text)?.[1] ?? [])
  if ([...names].sort().join() !== [...new Set(counted.map(({ load }) => load))].sort().join()) throw new Refused(`the README of ${series} has the loads ${names.join(', ')}, and its rounds have others`)
  const each = names.map((load) => {
    const own = counted.filter((one) => one.load === load)
    return { name: load, words: results.told(series, new RegExp(`(?<=^\\| \`${load}\`: )[^|]+(?= \\|)`)), ...share(about(load), own.length), waits: own.map(({ round, ms }): [string, number] => [round, ms]) }
  })
  const whole = share(about('went-on'), of)
  return {
    rounds: whole.of, ...whole,
    loads: {
      each, shortest: results.counted(about('silent'), 'worst', 'ms'), longest: results.counted(about('silent'), 'value', 'ms'),
      over: results.counted(`${series}-over-three`, 'value', 'rounds'), same: results.told(series, /The machine was not away for longer in them/),
      least: results.counted(about('least'), 'value', '%'), sure: results.told(series, /with 95% confidence/),
      plan: results.told(series, /The plan, the order and the seeds were public before the first crash/),
    },
  }
}

// The same crash as in the series `like`, once more with another build. The page has only its count.
function toLike(id: string, name: string, like: Run | Tally, results: Results, sample: boolean, underLoads: boolean): Tally {
  const { silences, ...counts } = isRun(like) && like.servers === 1 ? likeSingle(name, like, results, sample) : likeCluster(name, like, results)
  return { id, like: like.id, ...results.at(name), real: like.real, servers: like.servers, ...('among' in like ? { among: like.among } : {}), sample, ...counts, ...(underLoads ? overLoads(results, name, silences, counts.of.value) : {}), longest: longestOf(results, silences), plain: null }
}

function likeSingle(name: string, like: Run, results: Results, sample: boolean): Overall & Pick<Tally, 'version'> {
  const raw = results.round(name)
  refuseOther(sample, raw.sample)
  if (raw.servers !== 1 || raw.real !== like.real) throw new Refused(`it is not the same crash as in ${like.folder}: ${raw.servers} ${raw.real ? 'real' : 'virtual'}`)
  return { version: raw.version, ...overSingle(results, name, raw) }
}

// These rounds are in archives, so all that there is of them is summary.txt. It has a line for each machine and for each server
// that crashed.
function likeCluster(name: string, like: Run | Tally, results: Results): Overall & Pick<Tally, 'version'> {
  const summary = `${name}/summary.txt`
  const lines = results.lines(summary)
  const [, version, commit] = lines.map((text) => /: \d+ runs?, (vx \S+), built from [^.]+\. Tests at ([0-9a-f]{40}): /.exec(text)).find(Boolean) ?? []
  if (!version || !commit) throw new Refused(`${summary} does not name its build`)
  const crashed: number[] = []
  for (const text of lines) {
    if (/^run \d+\b/.test(text)) crashed.push(0)
    else if (/^server \d+: crashed /.test(text)) crashed[crashed.length - 1]! += 1
  }
  const counts = overCluster(results, `${name}/1`, commit)
  same(`${name.replaceAll('/', '-')}-runs`, [counts.rounds.value], [crashed.length])
  if (crashed.some((n) => n !== like.servers)) throw new Refused(`it is not the same crash as in ${like.folder}: ${crashed.join(', ')} servers crashed, not ${like.servers} each time`)
  return { version, ...counts }
}

// The commit that holds a file or a folder as it is now. Null: git does not hold it, or holds something else.
export function keptIn(repo: string): Kept {
  return (path) => {
    const git = (...args: string[]) => execFileSync('git', args, { cwd: repo, encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] }).trim()
    try {
      return git('status', '--porcelain', '--', path) === '' ? git('log', '-1', '--format=%H', '--', path) || null : null
    } catch {
      return null
    }
  }
}

function main(args: string[]): number {
  const flag = (name: string, otherwise: string): string => (args.includes(name) ? args[args.indexOf(name) + 1] : undefined) ?? otherwise
  const site = join(import.meta.dirname, '..')
  const repo = join(site, '..')
  const sample = args.includes('--sample')
  const out = flag('--out', join(site, 'public', 'data'))
  const docs = flag('--docs', join(repo, 'docs'))
  const root = flag('--results', sample ? join(site, 'tests', 'rounds', 'sample') : join(repo, 'results'))
  const named = JSON.parse(readFileSync(flag('--rounds', sample ? join(site, 'tests', 'rounds', 'rounds.json') : join(site, 'rounds.json')), 'utf8')) as Record<string, Named>

  // Folders outside the repository are for tests of this script, and a sample is never published: there the newest commit does.
  const newest = execFileSync('git', ['rev-parse', 'HEAD'], { cwd: repo, encoding: 'utf8' }).trim()
  const inside = !/^\.\.|:/.test(relative(repo, root))
  const keptAt = sample || !inside ? () => newest : keptIn(repo)

  const runs: Series[] = []
  let notes: string[] = []
  let name = 'the results'
  let results: Results | undefined
  try {
    results = new Results(root, docs, sample ? 'site/tests/rounds/sample' : 'results', sample, keptAt)
    notes = results.notes
    const like = (one: Named): boolean => 'like' in one
    // What a series is compared with comes before it.
    for (const [id, entry] of Object.entries(named).sort(([, a], [, b]) => Number(like(a)) - Number(like(b)))) {
      name = entry.ours
      if ('like' in entry) {
        const other = runs.find((one): one is Run | Tally => one.id === entry.like && isCounted(one))
        if (!other) throw new Refused(`there is no series ${entry.like} to compare it with`)
        runs.push(toLike(id, name, other, results, sample, entry.loads === true))
        continue
      }
      if ('watched' in entry) {
        runs.push({ id, ...toWatch(name = entry.ours, results, sample, true), plain: toWatch(name = entry.plain, results, sample, false) })
        continue
      }
      const { ours, plain, table, text, jobs } = entry
      if (jobs) {
        runs.push(toJobs(id, ours, plain, results, sample))
        continue
      }
      if (text) {
        runs.push({ id, ...toSide(name = ours, results, sample, true), plain: toSide(name = plain, results, sample, false) })
        continue
      }
      if (table) {
        runs.push(toTally(id, toPart(name = ours, results, sample), toPart(name = plain, results, sample), results))
        continue
      }
      const control = toControl(name = plain, results, sample)
      runs.push(toRun(id, name = ours, results, sample, control, entry.loads === true))
    }
  } catch (fault) {
    if (!(fault instanceof Refused)) throw fault
    console.error(`refused ${name}: ${fault.message}`)
    return 1
  } finally {
    results?.done()
  }

  // Every round is accepted before the first byte is written.
  mkdirSync(out, { recursive: true })
  for (const run of runs) writeFileSync(join(out, `${run.id}.json`), JSON.stringify(run) + '\n')
  for (const old of readdirSync(out)) if (old.endsWith('.json') && !runs.some((run) => `${run.id}.json` === old)) rmSync(join(out, old))
  console.log(`rounds read: ${Object.entries(named).map(([id, one]) => `${id} (${[one.ours, 'plain' in one ? one.plain : undefined].filter(Boolean).join(', ')})`).join(', ')}${sample ? ', sample data' : ''}`)
  for (const note of notes) console.log(`note: ${note}`)
  return 0
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.exit(main(process.argv.slice(2)))
}
