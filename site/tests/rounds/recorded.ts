// A made-up round in the form in which tests/rounds/record.py of the repository writes a recorded one. The samples beside this
// file are rounder than that: here answers come every few ms, the caller rests before its second question, it still gets an
// answer after the panic was seen, the second Linux is seen only after the machine runs on it, the last answer but two is one
// that the machine gives by itself, and the recording goes on after the last question.
import { mkdirSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { type Asked, putAnswers, sums } from './make-sample.ts'

// When the panic was seen, the last answer before the silence, the first one after it, and when the second Linux was seen.
export const made = { panic: 882, last: 895, back: 4943, seen: 5204, over: 6900, end: 7300 }

export function putRecorded(root: string, id: string, meta: object, change: (rows: Asked[]) => Asked[] = (rows) => rows): string {
  const dir = join(root, id)
  mkdirSync(dir, { recursive: true })
  const put = (name: string, ...rows: object[]) => writeFileSync(join(dir, name), rows.map((row) => JSON.stringify(row) + '\n').join(''))

  const times = [34, 342]
  while (times.at(-1)! < made.last) times.push(Math.min(made.last, times.at(-1)! + [6, 9, 14][times.length % 3]!))
  const before = times.length
  for (let t = made.back; t < 6200; t += [7, 12, 9][times.length % 3]!) times.push(t)
  times.push(times.at(-1)! + 209, times.at(-1)! + 250, times.at(-1)! + 260)
  const rows: Asked[] = times.map((t, i) => ({ asked: i === 0 ? 0 : i === 1 ? 334 : times[i - 1]! + 1, t, count: i + 1 }))
  putAnswers(dir, change(rows), made.end)

  // The log of the caller: its own clock begins a little before its first question.
  const log = (step: string, t: number, data: object) => ({ step, t_ms: t + 15, data })
  put('witness.jsonl', log('open', 0, {}), log('second_linux', made.seen, {}), log('kernel_changed', made.seen + 1, {}), log('stream', made.over, { result: 'continuous' }))
  put('verdict.json', { python: 'PASS', go: 'PASS', reasons: ['crash_survived'], silence_ms: made.back - made.last })
  put('meta.json', { run_id: id, clock: 'caller', date_utc: '2026-12-23T00:00:00.000000+00:00', servers: 1, real: false, virtax: true, stage: 'second_linux', expected: 'PASS', observed: 'PASS', ...meta })
  writeFileSync(join(dir, 'console-7.log'), '[   17.291993] Kernel panic - not syncing: sysrq triggered crash\n')
  const event = (step: string, t: number, server: number, count: number | null, text: string, line: number, more: object = {}) =>
    ({ t_ms: t, step, server, count, text, kind: step === 'panic' ? 'planted crash' : 'recorded', file: step === 'panic' ? 'console-7.log' : 'witness.jsonl', line, ...more })
  put('events.jsonl',
    event('panic', made.panic, 1, before - 1, '[   17.291993] Kernel panic - not syncing: sysrq triggered crash', 1, { asked_ms: 620, seen_ms: made.panic, seen_by: 'driver' }),
    event('second_linux', made.seen, 1, null, 'second_linux', 2),
    event('kernel_changed', made.seen + 1, 1, null, 'kernel_changed', 3),
    event('machine_runs', made.over, 0, null, 'continuous', 4))
  writeFileSync(join(dir, 'SHA256SUMS'), sums(dir))
  return dir
}
