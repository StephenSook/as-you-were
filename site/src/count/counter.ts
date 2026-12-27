// Counts what a caller got on two connections while the servers under one machine crashed: every line, every start, and the
// silence at each crash. The rules are those of tests/hundred/count.py. That one also reads the packets, the machine's own
// file and the consoles. Nothing here knows of a page, so that the tests run the same code.
export type Side = 'asks' | 'listens'
export type Recording = Record<Side | 'panics', string>
export type Edit = { side: Side; line: number; kind: 'remove' | 'repeat' | 'start' }
export type Reason =
  | 'has the wrong form' | 'is missing' | 'came twice' | 'is out of order' | 'is for another number' | 'has an earlier time than the one before it'
  | 'reports a wrong page' | 'names another start of the machine' | 'names another start of the program'
  | 'came after the stop' | 'has the wrong stop number' | 'has no stop' | 'has no answers' | `has no long silence on ${Side}`
export type Fault = { file: Side | 'panics'; line: number; reason: Reason }
export type Counts = { lines: number; missing: number; twice: number; order: number }
export type Pair = { asks: number; listens: number; server: string }
export type Progress = { counts: Counts; starts: number; pair: Pair }
type Panic = { from: number; to: number; server: string }

// All times are in ns. Each panic has a silence of its own that is longer than this.
const LONG = 600_000_000
// For so long after a panic a last line of the dying Linux can still come.
const DYING = 1_000_000_000

// What the page counts as out of order.
const misplaced: Reason[] = ['is out of order', 'is for another number', 'has an earlier time than the one before it']

// asked at, came at, the number that was due | the machine's line: count, number asked, its start, its program's start, up for,
// looks at its memory, wrong pages
const ANSWER = /^(\d+) (\d+) (\d+) (\d+) (\d+) ([a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}) ([a-f0-9]{16}) \d+\.\d{3} \d+ (\d+)$/
const STOPPED = /^(\d+) (\d+) (\d+) stopped$/
const PANIC = /^(\d+) (\d+) ([AB])$/

// The rows of a text, with one of them changed. The text itself stays as it is, and there is never a second one of its size.
function* rows(text: string, edit?: Edit): Generator<string> {
  let line = 0
  for (let at = 0; at < text.length; ) {
    const next = text.indexOf('\n', at)
    const end = next < 0 ? text.length : next
    let row = text.slice(at, end)
    at = end + 1
    line++
    if (line === edit?.line) {
      if (edit.kind === 'remove') continue
      if (edit.kind === 'repeat') yield row
      if (edit.kind === 'start') row = row.replace(/^((?:\d+ ){5})(.)/, (_, before: string, digit: string) => before + (digit === '0' ? '1' : '0'))
    }
    yield row
  }
}

// A number past 2 ** 53 would be read as another one.
const exact = (...numbers: number[]): boolean => numbers.every(Number.isSafeInteger)

class Findings {
  faults = 0
  malformed = 0
  first?: Fault
  machines = new Map<string, Fault & { uses: number }>()
  programs = new Map<string, Fault & { uses: number }>()

  add(file: Fault['file'], line: number, reason: Reason, howMany = 1): void {
    this.faults += howMany
    this.first ??= { file, line, reason }
  }

  bad(file: Fault['file'], line: number): void {
    this.malformed++
    this.add(file, line, 'has the wrong form')
  }

  named(starts: Findings['machines'], id: string, fault: Fault): void {
    const known = starts.get(id)
    if (known) known.uses++
    else starts.set(id, { ...fault, uses: 1 })
  }

  // Of two starts the one with a single line is the strange one, also when it is the first of all.
  close(): void {
    for (const starts of [this.machines, this.programs]) {
      if (starts.size < 2) continue
      const all = [...starts.values()]
      const { file, line, reason } = all.find(({ uses }) => uses === 1) ?? all[1]!
      this.add(file, line, reason, starts.size - 1)
    }
  }
}

function readPanics(text: string, found: Findings): Panic[] {
  const panics: Panic[] = []
  let line = 0
  for (const row of rows(text)) {
    line++
    const [, from, to, server] = PANIC.exec(row) ?? []
    if (!server || !exact(Number(from), Number(to)) || Number(from) > Number(to)) {
      found.bad('panics', line)
      continue
    }
    const before = panics.at(-1)
    if (before && Number(from) <= before.to) found.add('panics', line, 'has an earlier time than the one before it')
    panics.push({ from: Number(from), to: Number(to), server })
  }
  if (panics.length === 0) found.add('panics', 1, 'is missing')
  return panics
}

// Reads one connection and stops after each panic, so that both can be shown side by side. A silence belongs to one panic at
// most. A long one without a panic is a wait and no fault: it is counted by itself.
function* scan(side: Side, text: string, panics: Panic[], found: Findings, edit?: Edit, end = 0) {
  const seen = new Set<number>()
  const counts: Counts = { lines: 0, missing: 0, twice: 0, order: 0 }
  const gaps: number[] = []
  const others = { longest: 0, long: 0 }
  let [line, last, high, stop] = [0, 0, 0, 0]
  let before: number | undefined
  const panic = (ns: number): { ns: number; counts: Counts } => {
    gaps.push(ns)
    if (ns === 0) found.add('panics', gaps.length, `has no long silence on ${side}`)
    return { ns, counts: { ...counts, missing: high - seen.size } }
  }

  for (const row of rows(text, edit?.side === side ? edit : undefined)) {
    line++
    // Only the machine that is listened to says goodbye, with the number that would have come next.
    const goodbye = side === 'listens' && !stop ? STOPPED.exec(row)?.slice(1).map(Number) : undefined
    if (goodbye && exact(...goodbye) && goodbye[0]! <= goodbye[1]! && goodbye[2]! > 0) {
      stop = goodbye[2]!
      if (goodbye[1]! < (before ?? 0)) found.add(side, line, 'has an earlier time than the one before it')
      continue
    }
    const answer = ANSWER.exec(row)
    const [sent, came, due, count, asked, wrong] = [1, 2, 3, 4, 5, 8].map((at) => Number(answer?.[at])) as [number, number, number, number, number, number]
    if (!answer || !exact(sent, came, due, count, asked, wrong) || sent > came || count < 1) {
      found.bad(side, line)
      continue
    }
    const strange: Reason[] = []
    if (stop) strange.push('came after the stop')
    if (seen.has(count)) strange.push('came twice')
    else if (count < high) strange.push('is out of order')
    if (due !== count || asked !== count) strange.push('is for another number')
    if (came < (before ?? 0)) strange.push('has an earlier time than the one before it')
    if (wrong) strange.push('reports a wrong page')
    for (const reason of strange) found.add(side, reason === 'came twice' ? count : line, reason)
    found.named(found.machines, answer[6]!, { file: side, line, reason: 'names another start of the machine' })
    found.named(found.programs, answer[7]!, { file: side, line, reason: 'names another start of the program' })
    counts.lines++
    if (seen.has(count)) counts.twice++
    if (strange.some((reason) => misplaced.includes(reason))) counts.order++
    seen.add(count)
    last = count
    high = Math.max(high, count)

    if (before !== undefined) {
      while (gaps.length < panics.length && before > panics[gaps.length]!.to + DYING) yield panic(0)
      const [ns, next] = [came - before, panics[gaps.length]]
      if (ns > LONG && next && came >= next.from) yield panic(ns)
      else {
        others.longest = Math.max(others.longest, ns)
        if (ns > LONG) others.long++
      }
    }
    before = came
  }
  if (seen.size === 0) found.add(side, 1, 'has no answers')
  while (gaps.length < panics.length) yield panic(0)
  if (side === 'listens' && !stop) found.add(side, line + 1, 'has no stop')
  if (stop && stop <= high) found.add(side, line, 'has the wrong stop number')
  // The connection that asks has no goodbye. For a changed copy the end of the original says that the last line was there.
  counts.missing = Math.max(high, end, stop - 1) - seen.size
  if (counts.missing > 0) {
    let first = 1
    while (seen.has(first)) first++
    found.add(side, first, 'is missing', counts.missing)
  }
  return { ...counts, last, gaps, others }
}

const sum = (a: Counts, b: Counts): Counts => ({ lines: a.lines + b.lines, missing: a.missing + b.missing, twice: a.twice + b.twice, order: a.order + b.order })

// `change` counts the recording with one line changed. `ends` are the last numbers of the original.
export function count(data: Recording, progress?: (step: Progress) => void, change?: { edit: Edit; ends: Record<Side, number> }) {
  const found = new Findings()
  const panics = readPanics(data.panics, found)
  const [a, b] = (['asks', 'listens'] as const).map((side) => scan(side, data[side], panics, found, change?.edit, change?.ends[side])) as [ReturnType<typeof scan>, ReturnType<typeof scan>]
  const pairs: Pair[] = []
  let [asks, listens] = [a.next(), b.next()]
  while (!asks.done && !listens.done) {
    const pair = { asks: asks.value.ns, listens: listens.value.ns, server: panics[pairs.length]!.server }
    pairs.push(pair)
    progress?.({ counts: sum(asks.value.counts, listens.value.counts), starts: found.machines.size, pair })
    ;[asks, listens] = [a.next(), b.next()]
  }
  if (!asks.done || !listens.done) throw new Error('the two connections have not the same number of panics')
  found.close()
  const { faults, first, malformed } = found
  return { asks: asks.value, listens: listens.value, pairs, counts: sum(asks.value, listens.value), starts: found.machines.size, faults, first, malformed }
}

export type Result = ReturnType<typeof count>
export const ms = (ns: number): number => Math.round(ns / 1_000_000)
