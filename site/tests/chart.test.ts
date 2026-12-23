// The part of a run that the chart shows. In a real round the crash can come less than half a second after the first answer.
import { expect, test } from '@playwright/test'
import type { Control, Run } from '../src/data/run.ts'
import { chartHtml } from '../src/evidence/chart.ts'

// Answers every 100 ms from `first`, a panic, and a silence after it. Counts and times are made up.
function made(first: number, panic: number, back: number): Run {
  const samples: [number, number][] = []
  for (let t = first, n = 1; t <= back + 6000; t += 100) if (t <= panic || t >= back) samples.push([t, n++])
  return {
    id: 'made', commit: '0'.repeat(40), date_utc: '2026-12-20T00:00:00Z', servers: 1, real: false, virtax: true, clock: 'caller', sample: true,
    pause_ms: back - samples.findLast(([t]) => t <= panic)![0], samples, sample_lines: samples.map((_, i) => i + 2),
    events: [{ t_ms: panic, server: 1, step: 'panic', count: null, text: 'Kernel panic', file: 'console-1.log', line: 1, kind: 'planted crash' }],
  }
}

const range = (svg: string): [number, number] => [Number(svg.match(/data-t0="(-?\d+)"/)![1]), Number(svg.match(/data-t1="(-?\d+)"/)![1])]

test('the chart begins 2 s before the crash, or where the recording begins', () => {
  expect(range(chartHtml(made(500, 4000, 5200), ''))).toEqual([2000, 9000])
  expect(range(chartHtml(made(0, 409, 1900), ''))).toEqual([0, 5409])
})

test('a control shows as much time before and after its crash as the run beside it', () => {
  const run = made(0, 409, 1900)
  const { pause_ms, ...plain } = made(0, 4000, 5200)
  const samples = plain.samples.filter(([t]) => t <= 4000)
  const control: Control = { ...plain, samples, role: 'control', verdict: 'FAIL', silence: { from: 4000, to: 18_000, ms: 14_000, back: null } }
  expect(range(chartHtml(control, '', run))).toEqual([4000 - 409, 9000])
})
