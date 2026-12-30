// The moments of the replay as words, and the links to them. tape.spec.ts moves the slider in a browser.
import { expect, test } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { mkdtempSync, readFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import type { Run } from '../src/data/run.ts'
import { replay, stageHtml } from '../src/stage/render.ts'
import { filesHtml, here, momentOf, there } from '../src/stage/tape.ts'

// Two answers, a silence of 700 ms, and two answers. On virtax alone the crash came 1,000 ms later in the recording.
const panic = (t_ms: number) => ({ t_ms, server: 1, step: 'panic', count: null, text: '', file: 'c.log', line: 1, kind: 'planted crash' })
const run = {
  version: 'vx 0.1.19+ayw.0123456789abcdef', earlier: true, sample: false, folder: 'results/ours/b-1', kept: 'abc', answers: 'judged/g.jsonl',
  samples: [[100, 1], [200, 2], [900, 3], [1000, 4]], sample_lines: [5, 6, 7, 8], silences: [[200, 900]], pause_ms: 700, events: [panic(250)],
  plain: { version: 'vx 0.1.19', folder: 'results/plain/d-1', kept: 'def', answers: 'judged/g.jsonl', samples: [[1100, 11], [1200, 12]], sample_lines: [21, 22], events: [panic(1250)] },
} as unknown as Run

test('a link leads to the silence, to the answer after it, or to a time of the recording', () => {
  expect(momentOf(run, '#silence')).toBe(550)
  expect(momentOf(run, '#answer')).toBe(900)
  expect(momentOf(run, '#at=640')).toBe(640)
  // Not to before the run or after it, and not to a time that is none.
  expect([momentOf(run, '#at=0'), momentOf(run, '#at=99999')]).toEqual([100, 1000])
  for (const hash of ['', '#', '#run', '#at=', '#at=-5', '#at=1e3', '#at=12x', '#at-250-1-panic', '#at=1234567890']) expect(momentOf(run, hash), hash).toBeUndefined()
})

test('at each moment both sides are told, with the crashes at one place', () => {
  expect([200, 201, 899, 900].map((t) => here(run, t))).toEqual(['Answer 2', 'No answer for 1 of 700 ms', 'No answer for 699 of 700 ms', 'Answer 3'])
  // 1,000 ms later on its own clock. Its count began elsewhere, so no number of it stands beside the other one.
  expect([150, 200, 201, 1000].map((t) => there(run, t))).toEqual([
    'virtax alone: still answering', 'virtax alone: still answering', 'virtax alone: no more answers', 'virtax alone: no more answers',
  ])
})

test('beside a moment stand the round, the build and the line of the raw file, for both sides', () => {
  const html = filesHtml(run, 'https://x.y/z', 899)
  expect(html.replace(/<[^>]*>/g, '')).toBe('My change, an earlier build, 0123456789abcdef: ours/b-1, g.jsonl:6. virtax v0.1.19 alone, its last answer: plain/d-1, g.jsonl:22.')
  expect(filesHtml(run, 'https://x.y/z', 150).replace(/<[^>]*>/g, '')).toMatch(/ virtax v0\.1\.19 alone: plain\/d-1, g\.jsonl:21\.$/)
  expect([...html.matchAll(/href="([^"]*)"/g)].map(([, href]) => href)).toEqual(['https://x.y/z/blob/abc/results/ours/b-1/judged/g.jsonl#L6', 'https://x.y/z/blob/def/results/plain/d-1/judged/g.jsonl#L22'])
  expect(filesHtml({ ...run, sample: true }, 'https://x.y/z', 899)).toMatch(/^Made-up sample\. Not a run\. /)
})

test('the page says that it is a replay, and of the made-up sample it does not say that it was a run', () => {
  expect(replay({ sample: false })).toBe('A replay of a recorded run, not a live machine.')
  expect(replay({ sample: true })).toBe('A replay of a made-up sample, not a run.')
})

// Where a bar is empty there was no answer, on either side.
test('the bars are drawn from the answers of both rounds', () => {
  const made = mkdtempSync(join(tmpdir(), 'tape-'))
  execFileSync(process.execPath, [join(import.meta.dirname, '..', 'scripts', 'build-run.ts'), '--sample', '--out', made])
  const data = JSON.parse(readFileSync(join(made, 'three.json'), 'utf8')) as Run
  const html = stageHtml(data, 'https://x.y/z', { proof: false, kernel: '', other: '', also: '', handed: '' })
  const [ours, plain] = [...html.matchAll(/<div class="lane"><svg viewBox="0 0 (\d+) 1"[^>]*><path d="([^"]*)"/g)]
    .map(([, wide, path]) => ({ wide: Number(wide), parts: [...path!.matchAll(/M(-?[\d.]+) 0h([\d.]+)/g)].map(([, from, long]) => [Number(from), Number(from) + Number(long)] as const) }))
  const lead = Number(/<input type="range" min="(\d+)"/.exec(html)![1])
  const panicOf = (of: Run | Run['plain']): number => of.events.find((e) => e.step === 'panic')!.t_ms
  for (const [of, drawn] of [[data, ours!], [data.plain, plain!]] as const) {
    const late = panicOf(of) - panicOf(data)
    const times = of.samples.map(([t]) => t - late - lead).filter((t) => t >= 0 && t <= drawn.wide)
    expect(times.length).toBeGreaterThan(10)
    for (const t of times) expect(drawn.parts.some(([from, to]) => t >= from && t <= to), `the answer at ${t}`).toBe(true)
  }
  for (const [from, to] of data.silences) expect(ours!.parts.filter(([a, b]) => b > from - lead + 80 && a < to - lead), `the silence from ${from}`).toEqual([])
  expect(plain!.parts).toHaveLength(1)
  expect(plain!.parts[0]![1]).toBeLessThan(ours!.wide / 2)
})
