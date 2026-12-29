// The counter behind /count/: it says of the recording what the other counter says, and each fault that it can name is planted here.
import { spawnSync } from 'node:child_process'
import { cpSync, mkdtempSync, readdirSync, readFileSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { mock } from 'node:test'
import { gzipSync } from 'node:zlib'
import { expect, test } from '@playwright/test'
import { count, ms, type Fault, type Progress, type Reason, type Recording } from '../src/count/counter.ts'
import { packed, recording } from './recording.ts'

const site = join(import.meta.dirname, '..')
const folder = join(site, '..', 'results', 'hundred', 'hundred-1')
const sides = ['asks', 'listens'] as const

test('the worker reports bytes across files, at most every 100 ms and at each file end', async () => {
  const plain = new TextEncoder().encode('some lines\n')
  const packed = gzipSync(plain)
  const total = plain.length + 2 * packed.length
  let time = 0
  const answers: Response[] = []
  const replies: unknown[] = []
  const worker = { onmessage: async (_event: { data: { folder: string } }) => {} }
  Object.assign(globalThis, { self: worker, postMessage: (reply: unknown) => replies.push(reply) })
  try {
    mock.method(performance, 'now', () => time)
    mock.method(globalThis, 'fetch', async () => answers.shift()!)
    const hashes = mock.method(crypto.subtle, 'digest')
    mock.method(console, 'error', () => {}) // The small files do not have the recording's hashes.
    await import('../src/count/worker.ts')
    const file = (bytes: Uint8Array, headers: HeadersInit = {}) => {
      let i = 0
      const pieces = [bytes.subarray(0, 1), bytes.subarray(1, 3), bytes.subarray(3)]
      return new Response(new ReadableStream({
        pull(stream) {
          time += 50
          stream.enqueue(pieces[i++]!)
          if (i === pieces.length) stream.close()
        },
      }, { highWaterMark: 0 }), { headers })
    }
    const length = { 'Content-Length': String(packed.length) }
    const run = async (last: Response) => {
      replies.length = 0
      answers.push(file(plain, { 'Content-Length': String(plain.length) }), file(packed, length), last)
      await worker.onmessage({ data: { folder: 'https://example.invalid/' } })
      expect(replies.pop()).toEqual({ problem: 'The recording differs from the files in the repository.' })
    }
    await run(file(packed, length))
    const before = plain.length + packed.length
    expect(replies).toEqual([
      { loading: { received: 3 } }, { loading: { received: plain.length } },
      { loading: { received: plain.length + 3 } }, { loading: { received: before } },
      { loading: { received: before + 3, total } }, { loading: { received: total, total } },
    ])
    for (const last of [file(plain), file(plain, { ...length, 'Content-Encoding': 'gzip' })]) {
      await run(last)
      expect(replies.slice(-2)).toEqual([
        { loading: { received: before + 3 } }, { loading: { received: before + plain.length } },
      ])
    }
    expect(hashes.mock.calls).toHaveLength(9)
    for (const call of hashes.mock.calls) expect(new Uint8Array(call.arguments[1] as ArrayBuffer)).toEqual(plain)
  } finally {
    mock.restoreAll()
    Reflect.deleteProperty(globalThis, 'self')
    Reflect.deleteProperty(globalThis, 'postMessage')
  }
})

test('it finds in the recording what the other counter found: each line, each silence, one start', () => {
  const steps: Progress[] = []
  const result = count(recording(), (step) => steps.push(step))
  const other = readFileSync(join(folder, 'second-count.txt'), 'utf8').replace(/,(?=\d{3})/g, '')
  for (const side of sides) {
    const { lines, last, gaps, others } = result[side]
    const sorted = [...gaps].sort((a, b) => a - b)
    const middle = (sorted[49]! + sorted[50]!) / 2
    expect(other).toContain(`The connection that ${side}: ${lines} lines, the last with the count ${last}, and`)
    expect(other).toContain(`  ${gaps.length} silences at a panic, from ${ms(sorted[0]!)} to ${ms(sorted.at(-1)!)} ms, the middle ${ms(middle)}. The longest other one: ${ms(others.longest)} ms, and ${others.long} of them were over 600 ms.`)
  }
  expect(other).toContain(`The machine's file has ${result.starts} start,`)
  expect(other.trimEnd().endsWith('HELD')).toBe(true)
  expect(result).toMatchObject({ starts: 1, faults: 0, malformed: 0, counts: { missing: 0, twice: 0, order: 0 } })
  expect(result.first).toBeUndefined()

  // Each pair of bars, as the loop that played the rounds wrote it down.
  const rounds = readFileSync(join(folder, 'rounds.txt'), 'utf8').replace(/,(?=\d{3})/g, '').trim().split('\n')
  expect(rounds).toHaveLength(100)
  expect(result.pairs.map(({ server, asks, listens }) => [server, String(ms(asks)), String(ms(listens))]))
    .toEqual(rounds.map((row) => /^ *\d+ ([AB]) .*silent (\d+) and (\d+) ms/.exec(row)!.slice(1)))
  // The page draws them one by one, while the lines are read.
  expect(steps.map(({ pair }) => pair)).toEqual(result.pairs)
  expect(steps.every(({ counts }, i) => counts.lines > (steps[i - 1]?.counts.lines ?? 0))).toBe(true)
})

for (const side of sides)
  test(`one changed line of the connection that ${side} is found at the first, a middle and the last line, and the original stays whole`, () => {
    const data = recording()
    const original = count(data)
    const ends = { asks: original.asks.last, listens: original.listens.last }
    for (const line of [1, Math.ceil(ends[side] / 2), ends[side]])
      for (const [kind, reason] of [['remove', 'is missing'], ['repeat', 'came twice'], ['start', 'names another start of the machine']] as const) {
        const changed = count(data, undefined, { edit: { side, line, kind }, ends })
        expect(changed, `${kind} ${line}`).toMatchObject({
          faults: 1, first: { file: side, line, reason }, starts: kind === 'start' ? 2 : 1,
          counts: { missing: Number(kind === 'remove'), twice: Number(kind === 'repeat'), order: 0 },
        })
      }
    expect(count(data)).toEqual(original)
  })

// A small recording: two lines on each connection, a crash between them, and the goodbye. The clock has as many digits as the real one.
const t = 258298254582973
const long = 700_000_000
const id = 'aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee'
const line = (n: number, at: number, but: { due?: number; asked?: number; machine?: string; program?: string; wrong?: number } = {}): string =>
  [at - 1, at, but.due ?? n, n, but.asked ?? n, but.machine ?? id, but.program ?? '1234567890abcdef', '1.000', 0, but.wrong ?? 0].join(' ')
const goodbye = (next: number, at: number): string => `${at - 1} ${at} ${next} stopped`
const small = (but: Partial<Record<keyof Recording, string[]>> = {}): Recording => {
  const both = [line(1, t), line(2, t + long)]
  const { asks = both, listens = [...both, goodbye(3, t + long + 1)], panics = [`${t + 1} ${t + 2} A`] } = but
  return { asks: asks.join('\n'), listens: `${listens.join('\n')}\n`, panics: panics.join('\n') }
}

test('the small recording is whole', () => {
  expect(count(small())).toMatchObject({ faults: 0, starts: 1, counts: { lines: 4, missing: 0, twice: 0, order: 0 } })
})

// Every fault that the counter has a name for. Another name does not compile without a row here.
const [one, two] = [line(1, t), line(2, t + long)]
const at = (file: Fault['file'], n: number, faults = 1) => ({ first: { file, line: n }, faults })
const planted: Record<Reason, [what: string, but: Parameters<typeof small>[0], found: { first: Omit<Fault, 'reason'>; faults: number }][]> = {
  'has the wrong form': [
    ['a line that is none', { asks: [one, 'no line', two] }, at('asks', 2)],
    ['an empty line', { listens: [one, '', two, goodbye(3, t + long + 1)] }, at('listens', 2)],
    ['a goodbye on the connection that asks', { asks: [one, two, goodbye(3, t + long + 1)] }, at('asks', 3)],
    ['a line that came before it was asked for', { asks: [one, two.replace(String(t + long), String(t + long - 2))] }, at('asks', 2, 2)],
    ['a line with the count 0', { asks: [line(0, t - 1), one, two] }, at('asks', 1)],
    ['a time that is too long to be read exactly', { asks: [one, two, line(3, 2 ** 53 + 2)] }, at('asks', 3)],
    ['a panic of a server that is not there', { panics: [`${t + 1} ${t + 2} A`, `${t + 3} ${t + 4} C`] }, at('panics', 2)],
    ['a panic whose time is too long to be read exactly', { panics: [`${t + 1} ${t + 2} A`, `${2 ** 53 + 2} ${2 ** 53 + 4} B`] }, at('panics', 2)],
    ['a goodbye whose number is too long', { listens: [one, two, `${t + long} ${t + long + 1} ${2 ** 53 + 2} stopped`] }, at('listens', 3, 2)],
    ['a goodbye that came before it was sent', { listens: [one, two, `${t + long + 2} ${t + long + 1} 3 stopped`] }, at('listens', 3, 2)],
    ['a goodbye with the number 0', { listens: [one, two, goodbye(0, t + long + 1)] }, at('listens', 3, 2)],
    ['a second goodbye', { listens: [one, two, goodbye(3, t + long + 1), goodbye(3, t + long + 2)] }, at('listens', 4)],
    ['a panic that ends before it began', { panics: [`${t + 1} ${t + 2} A`, `${t + 4} ${t + 3} B`] }, at('panics', 2)],
  ],
  'is missing': [
    ['a line in the middle', { asks: [one, line(3, t + long)] }, at('asks', 2)],
    ['the last line before the goodbye', { listens: [one, two, goodbye(4, t + long + 1)] }, at('listens', 3)],
    ['every panic', { panics: [] }, at('panics', 1)],
  ],
  'came twice': [['a line', { asks: [one, two, line(2, t + long + 1)] }, at('asks', 2)]],
  'is out of order': [['two lines', { asks: [line(2, t), line(1, t + long)] }, at('asks', 2)]],
  'is for another number': [
    ['the answer to another question', { asks: [one, line(2, t + long, { asked: 1 })] }, at('asks', 2)],
    ['a line at the place of another', { asks: [one, line(2, t + long, { due: 1 })] }, at('asks', 2)],
  ],
  'has an earlier time than the one before it': [
    ['a line', { asks: [one, two, line(3, t + long - 1)] }, at('asks', 3)],
    ['the goodbye', { listens: [one, two, goodbye(3, t + long - 1)] }, at('listens', 3)],
    // The second of them has no silence of its own on either connection.
    ['a panic', { panics: [`${t + 3} ${t + 4} A`, `${t + 1} ${t + 2} B`] }, at('panics', 2, 3)],
  ],
  'reports a wrong page': [['a line', { asks: [one, line(2, t + long, { wrong: 1 })] }, at('asks', 2)]],
  'names another start of the machine': [
    ['the last line', { asks: [one, line(2, t + long, { machine: id.replace('a', 'b') })] }, at('asks', 2)],
    ['the first line of all', { asks: [line(1, t, { machine: id.replace('a', 'b') }), two] }, at('asks', 1)],
  ],
  'names another start of the program': [['a line', { listens: [one, line(2, t + long, { program: '1234567890abcdee' }), goodbye(3, t + long + 1)] }, at('listens', 2)]],
  'came after the stop': [['a line', { listens: [one, two, goodbye(4, t + long + 1), line(3, t + long + 2)] }, at('listens', 4)]],
  'has the wrong stop number': [['a goodbye with a number that came', { listens: [one, two, goodbye(2, t + long + 1)] }, at('listens', 3)]],
  'has no stop': [['the connection that listens', { listens: [one, two] }, at('listens', 3)]],
  'has no answers': [['the connection that asks', { asks: [] }, at('asks', 1, 2)]],
  'has no long silence on asks': [
    ['a panic that this caller did not notice', { asks: [one, line(2, t + 5)] }, at('panics', 1)],
    ['a panic long before a silence', { panics: [`${t - 2_000_000_002} ${t - 2_000_000_001} A`, `${t + 1} ${t + 2} B`] }, at('panics', 1, 2)],
    ['two panics in one silence', { panics: [`${t + 1} ${t + 2} A`, `${t + 3} ${t + 4} B`] }, at('panics', 2, 2)],
  ],
  'has no long silence on listens': [['a panic that this caller did not notice', { listens: [one, line(2, t + 5), goodbye(3, t + 6)] }, at('panics', 1)]],
}

for (const [reason, cases] of Object.entries(planted))
  for (const [what, but, { first, faults }] of cases)
    test(`planted: ${what} ${reason}`, () => {
      const result = count(small(but))
      expect({ first: result.first, faults: result.faults }).toEqual({ first: { ...first, reason }, faults })
    })

test('each strange line is counted once in the sum that the page shows, also with two reasons', () => {
  const sums = (asks: string[]) => count(small({ asks })).asks
  for (const asks of [
    [line(2, t), line(1, t + long)],
    [one, line(2, t + long, { asked: 1 })],
    [one, two, line(3, t + long - 1)],
    [line(2, t), line(1, t + long, { due: 2 })],
  ]) expect(sums(asks), asks.join('\n')).toMatchObject({ twice: 0, order: 1 })
  expect(sums([one, two, line(2, t + long + 1), line(2, t + long + 2)])).toMatchObject({ lines: 4, missing: 0, twice: 2, order: 0 })
  expect(sums([one, line(2, t + long, { wrong: 1 })])).toMatchObject({ twice: 0, order: 0 })
})

test('faults of one kind are all counted, and the first of them is named', () => {
  const late = goodbye(5, t + long + 1)
  expect(count(small({ listens: [one, two, late] }))).toMatchObject({ faults: 2, first: { file: 'listens', line: 3, reason: 'is missing' }, counts: { missing: 2 }, malformed: 0 })
  expect(count(small({ asks: [one, 'no line', two, 'none'] }))).toMatchObject({ faults: 2, first: { file: 'asks', line: 2 }, malformed: 2 })
  const [b, c] = ['b', 'c'].map((letter) => id.replace('a', letter))
  expect(count(small({ asks: [one, line(2, t + long, { machine: b }), line(3, t + long + 1, { machine: c })] }))).toMatchObject({ faults: 2, starts: 3 })
})

test('a silence of 600 ms is none, and one ns more is one, on a clock of 15 digits', () => {
  const after = (ns: number) => count(small({ asks: [one, line(2, t + ns)] }))
  expect(after(600_000_000).first?.reason).toBe('has no long silence on asks')
  expect(after(600_000_001)).toMatchObject({ faults: 0, asks: { gaps: [600_000_001] } })
})

test('a last line can come within a second after a panic, and a long wait elsewhere is counted by itself', () => {
  // The panic was seen at t + 2. The last line before the silence comes so many ns later.
  const late = (ns: number) => count(small({ asks: [one, line(2, t + 2 + ns / 2), line(3, t + 2 + ns), line(4, t + 2 + ns + long)] }))
  expect(late(1_000_000_000)).toMatchObject({ faults: 0, asks: { gaps: [long], others: { longest: 500_000_002, long: 0 } } })
  expect(late(1_000_000_002)).toMatchObject({ faults: 1, first: { file: 'panics', line: 1, reason: 'has no long silence on asks' }, asks: { others: { longest: long, long: 1 } } })
  expect(count(small({ asks: [one, two, line(3, t + 3 * long)] }))).toMatchObject({ faults: 0, asks: { others: { longest: 2 * long, long: 1 } } })
  // A long wait that ended before the panic is not its silence.
  const three = [one, two, line(3, t + 3 * long)]
  expect(count({ asks: three.join('\n'), listens: [...three, goodbye(4, t + 3 * long + 1)].join('\n'), panics: `${t + long + 1} ${t + long + 2} A` }))
    .toMatchObject({ faults: 0, asks: { gaps: [2 * long], others: { longest: long, long: 1 } } })
})

test('the recording is packed only when it is the one that is named, and then unpacks to the same bytes', () => {
  const pack = (from: string, to: string) => spawnSync('python3', [join(site, 'scripts', 'count-data.py'), from, to], { encoding: 'utf8' })
  const [from, out] = ['from-', 'out-'].map((name) => mkdtempSync(join(tmpdir(), name))) as [string, string]
  for (const name of ['asks.txt.xz', 'listens.txt.xz', 'panics.txt']) cpSync(join(folder, name), join(from, name))
  expect(pack(from, out)).toMatchObject({ status: 0, stderr: '' })
  expect(readdirSync(out).sort()).toEqual(['asks.txt.gz', 'listens.txt.gz', 'panics.txt'])
  for (const name of ['asks.txt.gz', 'listens.txt.gz', 'panics.txt']) expect(readFileSync(join(out, name)).equals(packed(name)), name).toBe(true)

  const nothing = mkdtempSync(join(tmpdir(), 'out-'))
  writeFileSync(join(from, 'panics.txt'), readFileSync(join(folder, 'panics.txt'), 'utf8').replace(' B', ' A'))
  expect(pack(from, nothing)).toMatchObject({ status: 1, stderr: expect.stringContaining('is not the recording that src/count/recording.json names') })
  cpSync(join(folder, 'panics.txt'), join(from, 'panics.txt'))
  writeFileSync(join(from, 'asks.txt.xz'), readFileSync(join(folder, 'asks.txt.xz')).subarray(0, 1000))
  expect(pack(from, nothing).status).toBe(1)
  expect(readdirSync(nothing)).toEqual([])
})
