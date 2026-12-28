// The part of a run that the chart shows. In a real round the crash can come less than half a second after the first answer.
import { expect, test } from '@playwright/test'
import type { Control, Run } from '../src/data/run.ts'
import { chartSvg } from '../src/evidence/chart.ts'

// Answers every 100 ms from `first`, a panic, and a silence after it. Counts and times are made up.
function made(first: number, panic: number, back: number): Run {
  const samples: [number, number][] = []
  for (let t = first, n = 1; t <= back + 6000; t += 100) if (t <= panic || t >= back) samples.push([t, n++])
  const last = samples.findLast(([t]) => t <= panic)![0]
  return {
    id: 'made', servers: 1, machine: { n: 1, of: 1 }, sample: true,
    pause_ms: back - last, silences: [[last, back]], samples, sample_lines: samples.map((_, i) => i + 2),
    events: [{ t_ms: panic, server: 1, step: 'panic', count: null, text: 'Kernel panic', file: 'console-1.log', line: 1, kind: 'planted crash' }],
  } as unknown as Run
}
const drawn = (run: Run): string => chartSvg(run, run)

const range = (svg: string): [number, number] => [Number(svg.match(/data-t0="(-?\d+)"/)![1]), Number(svg.match(/data-t1="(-?\d+)"/)![1])]

test('the chart begins 2 s before the crash, or where the recording begins', () => {
  expect(range(drawn(made(500, 4000, 5200)))).toEqual([2000, 9000])
  expect(range(drawn(made(0, 409, 1900)))).toEqual([0, 5409])
})

test('the chart ends 5 s after the crash, or 1 s after a comeback that takes longer than 4 s', () => {
  expect(range(drawn(made(0, 3000, 7000)))).toEqual([1000, 8000])
  expect(range(drawn(made(0, 3000, 9500)))).toEqual([1000, 10_500])
  expect(drawn(made(0, 3000, 9500))).toContain('no answer for 6,500 ms')
})

// A recorded round has answers every few ms, and none of them at a full second.
test('the times under the chart are the crash, the comeback and the ends, each of them recorded', () => {
  const run = made(34, 882, 4934)
  const ticks = (svg: string) => [...svg.matchAll(/<text class="tick[^>]*>([\d,]+) ms</g)].map((m) => Number(m[1]!.replaceAll(',', '')))
  expect(ticks(drawn(run))).toEqual([34, 882, 4934, run.samples.findLast(([t]) => t <= 5934)![0]])
  // An end too near to one of them has no room.
  expect(ticks(drawn(made(0, 409, 1900)))).toEqual([409, 1900, 5400])
})

test('a caller that rests is not drawn as a silence', () => {
  const run = made(0, 4000, 5200)
  const samples = run.samples.filter(([t]) => t < 2300 || t > 3100)
  const svg = drawn({ ...run, samples, sample_lines: samples.map((_, i) => i + 1) })
  expect(svg.match(/class="silence"/g)).toHaveLength(1)
  expect(svg).toContain('no answer for 1,200 ms')
})

test('a control shows as much time before and after its crash as the run beside it', () => {
  const run = made(0, 409, 1900)
  const { id, pause_ms, silences, ...plain } = made(0, 4000, 5200)
  const samples = plain.samples.filter(([t]) => t <= 4000)
  const control = { ...plain, samples, role: 'control' } as unknown as Control
  const svg = chartSvg(control, run)
  expect(range(svg)).toEqual([4000 - 409, 9000])
  // Its line ends at the crash, and the shade after it goes on to the end of the chart.
  expect(svg.match(/<path class="count" d="([^"]*)"/)![1]!.match(/M/g)).toHaveLength(1)
  expect(svg.match(/class="silence"/g)).toHaveLength(1)
  expect(svg).toContain('no answer any more')
})

// Of one kind of round nobody wrote down when the line of the panic came. Its files have the time of the order to crash.
test('a crash of which only the order has a time is not drawn as a panic at that time', () => {
  const run = made(0, 1162, 3100)
  const [panic] = run.events
  const control = { ...run, role: 'control', events: [{ ...panic!, ordered: true }] } as unknown as Control
  const svg = chartSvg(control, run)
  expect(svg).toContain('<title>Server 1: order to crash at 1,162 ms</title>')
  expect(svg.match(/<text class="note word"[^>]*>([^<]*)</)![1]).toBe('order')
  expect(svg).not.toMatch(/panic(?! *")/)
  expect(drawn(run)).toContain('<title>Server 1: panic at 1,162 ms</title>')
  expect(drawn(run).match(/<text class="note word"[^>]*>([^<]*)</)![1]).toBe('panic')
})
