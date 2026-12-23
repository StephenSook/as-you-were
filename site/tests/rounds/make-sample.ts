// Writes the sample run folders. They are fixtures with made-up content, and every file in them says so.
import { createHash } from 'node:crypto'
import { mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'

const note = 'sample, not a run: made by make-sample.ts'

// A control has no pause: after the crash no answer comes any more.
type Shape = { id: string; servers: number; virtax: boolean; first: number; panic: number; pause: number; end: number; control?: true }

const shapes: Shape[] = [
  { id: 'sample', servers: 3, virtax: true, first: 1200, panic: 4000, pause: 1200, end: 10000 },
  { id: 'sample-one', servers: 1, virtax: false, first: 500, panic: 3000, pause: 1100, end: 8000 },
  { id: 'sample-plain', servers: 1, virtax: true, first: 300, panic: 3000, pause: Infinity, end: 9000, control: true },
]

export function sums(dir: string): string {
  const names = readdirSync(dir).filter((n) => n !== 'SHA256SUMS').sort()
  const lines = names.map((n) => `${createHash('sha256').update(readFileSync(join(dir, n))).digest('hex')}  ${n}`)
  return [`# ${note}`, ...lines].join('\n') + '\n'
}

function write(root: string, s: Shape): void {
  const dir = join(root, s.id)
  rmSync(dir, { recursive: true, force: true })
  mkdirSync(dir, { recursive: true })
  const put = (name: string, text: string) => writeFileSync(join(dir, name), text)
  const json = (v: unknown) => JSON.stringify(v, null, 2) + '\n'
  const jsonl = (rows: unknown[]) => rows.map((r) => JSON.stringify(r)).join('\n') + '\n'

  put('meta.json', json({
    sample: true,
    note,
    run_id: s.id,
    commit: '0636515b3e3cdd315459a1f82685ebc284210f11',
    date_utc: '2026-12-23T00:00:00Z',
    servers: s.servers,
    real: false,
    virtax: s.virtax,
    clock: 'caller',
    ...(s.control ? { expected: 'FAIL', observed: 'FAIL' } : {}),
  }))
  put('cases.json', json({ sample: true, note, cases: [{ name: 'crash every server at once', expected: s.control ? 'the machine is gone' : 'the machine goes on' }] }))
  const verdict = s.control ? 'FAIL' : 'PASS'
  put('verdict.json', json({ sample: true, note, python: verdict, go: verdict }))
  put('guest.jsonl', jsonl([{ sample: true, note, boot_id: 'sample-boot-id', when: 'before' }, { sample: true, note, boot_id: 'sample-boot-id', when: 'after' }]))

  // One reply every 100 ms, none during the pause. The step sizes are fixed so that the folder never changes.
  const csv = [`# ${note}`, 't_ms,count']
  const replies: { sample: true; t_ms: number; count: number }[] = []
  let count = s.first
  let seed = s.first
  for (let t = 0; t <= s.end; t += 100) {
    if (t > s.panic && t < s.panic + s.pause) {
      csv.push(`${t},`)
      continue
    }
    if (t === s.panic + s.pause) count += 1
    else if (t > 0) {
      seed = (seed * 1103515245 + 12345) % 2147483648
      count += 33 + (seed % 9)
    }
    csv.push(`${t},${count}`)
    replies.push({ sample: true, t_ms: t, count })
  }
  put('count.csv', csv.join('\n') + '\n')
  put('caller.jsonl', jsonl(replies))
  const after = replies.find((r) => r.t_ms === s.panic + s.pause)?.count ?? null

  const events: unknown[] = []
  for (let n = 1; n <= s.servers; n++) {
    const late = (n - 1) * 8
    const steps = [
      ['panic', s.panic + 3 + late, null, 'Kernel panic - not syncing: sysrq triggered crash', 'planted crash'],
      ['second_linux', s.panic + 612 + late * 3, null, 'Linux version 7.0.0 (second kernel)', 'recorded'],
      ['machine_runs', s.panic + s.pause + late * 3, n === 1 ? after : null, `machine m-${n} runs where it was`, 'recorded'],
      ['full_server', s.panic + s.pause + 280 + late * 5, null, 'all processors and all memory are back', 'recorded'],
      ['protected', s.panic + 3900 + late * 7, null, 'next second kernel loaded', 'recorded'],
    ] as const
    const lines = ['sample: [  412.004117] sysrq: Trigger a crash']
    for (const [step, t_ms, c, text, kind] of s.control ? steps.slice(0, 1) : steps) {
      lines.push(`sample: [  ${(t_ms / 1000 + 408).toFixed(6)}] ${text}`)
      events.push({ sample: true, t_ms, server: n, step, count: c, text, file: `console-${n}.log`, line: lines.length, kind })
    }
    put(`console-${n}.log`, lines.join('\n') + '\n')
  }
  put('events.jsonl', jsonl(events))
  put('SHA256SUMS', sums(dir))
}

// The facts file as the evidence page reads it: one entry for each run and for each control.
function facts(): string {
  const commit = '0636515b3e3cdd315459a1f82685ebc284210f11'
  const entry = (run: Shape, more: object) => ({ sample: true, note, unit: 'rounds', n: 3, commit, run: run.id, ...more })
  const [three, one, plain] = shapes as [Shape, Shape, Shape]
  const control = { value: 0, worst: null, must_fail: true, source_line: `site/tests/rounds/${plain.id}/verdict.json:4` }
  return JSON.stringify({
    'run-a': entry(one, { value: 3, worst: one.pause, source_line: `site/tests/rounds/${one.id}/verdict.json:4` }),
    'run-b': entry(three, { value: 3, worst: three.pause, source_line: `site/tests/rounds/${three.id}/verdict.json:4` }),
    'control-plain': entry(plain, control),
    'control-no-kept-disk': entry(plain, control),
    'control-no-capture': entry(plain, control),
  }, null, 2) + '\n'
}

export function makeSamples(root: string): string[] {
  for (const s of shapes) write(root, s)
  writeFileSync(join(root, 'sample-facts.json'), facts())
  return shapes.map((s) => s.id)
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  console.log(makeSamples(process.argv[2] ?? import.meta.dirname).join(' '))
}
