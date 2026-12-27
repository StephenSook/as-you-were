import { spawnSync } from 'node:child_process'
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { basename, dirname, join } from 'node:path'
import { expect, test } from '@playwright/test'
import type { Run } from '../src/data/run.ts'
import { recoveryIn } from '../scripts/recovery.ts'
import { readComeback } from '../scripts/rounds.ts'
import { stateAt } from '../src/stage/state.ts'

const site = join(import.meta.dirname, '..')
const { real } = JSON.parse(readFileSync(join(site, 'rounds.json'), 'utf8')) as { real: { ours: string; plain: string } }
const series = dirname(real.ours)
const facts = JSON.parse(readFileSync(join(site, '../results/facts.json'), 'utf8')) as Record<string, { value: number; worst: number | null }>
const steps = ['stop', 'linux', 'told', 'drives', 'storage', 'network', 'goes', 'answer']

// The same table as people read it: the rows of docs/NUMBERS.md below that heading, without their marks.
const page = readFileSync(join(site, '../docs/NUMBERS.md'), 'utf8').split('## What is in the two seconds of silence\n')[1]!.split('\n## ')[0]!
const written = page.split('\n').filter((line) => line.startsWith('|')).map((line) => line.replace(/<!--.*?-->/g, '').split('|').slice(1, -1).map((cell) => cell.trim()))

test('each real crash uses its own column, even under another run id', () => {
  const table = readFileSync(join(site, '../results', series, 'two-seconds.txt'), 'utf8')
  const rounds = table.split('\n')[0]!.trim().split(/\s+/).slice(1)
  expect(rounds).toContain(basename(real.ours))
  expect(rounds.length).toBeGreaterThan(1)
  const out = mkdtempSync(join(tmpdir(), 'recovery-'))
  const list = join(out, 'rounds.json')
  writeFileSync(list, JSON.stringify(Object.fromEntries(rounds.map((name) => [name, { ...real, ours: `${series}/${name}` }]))))
  const built = spawnSync(process.execPath, ['scripts/build-run.ts', '--rounds', list, '--out', out], { cwd: site, encoding: 'utf8' })
  expect(built.stderr).toBe('')
  expect(built.status).toBe(0)
  for (const name of rounds) {
    const run = JSON.parse(readFileSync(join(out, `${name}.json`), 'utf8')) as Run
    expect(run.plain).not.toHaveProperty('recovery')
    expect(run.recovery?.map((part) => part.step)).toEqual(steps)
    // Two programs read the steps of the server, and they find the same ones. Without the caller's pings the first part and the last one
    // are only known to lie in what is left, and the table has them there.
    const hole = run.silences.find(([a, b]) => b - a === run.pause_ms)!
    const own = recoveryIn(readComeback(join(site, '../results', series, name)), hole)
    expect(own.slice(1, -1).map(({ step, min_ms, max_ms }) => ({ step, min_ms, max_ms }))).toEqual(run.recovery!.slice(1, -1).map(({ step, min_ms, max_ms }) => ({ step, min_ms, max_ms })))
    for (const i of [0, steps.length - 1]) {
      expect(own[i]!.min_ms).toBeLessThanOrEqual(run.recovery![i]!.min_ms)
      expect(own[i]!.max_ms).toBeGreaterThanOrEqual(run.recovery![i]!.max_ms)
    }
    const column = written[0]!.indexOf(name)
    expect(column).toBeGreaterThan(0)
    const said = run.recovery!.map(({ min_ms, max_ms }) => `${min_ms === max_ms ? min_ms : `${min_ms} to ${max_ms}`} ms`)
    expect([...said, `${run.pause_ms.toLocaleString('en-US')} ms`]).toEqual(written.slice(2).map((row) => row[column]))
    const [from, to] = run.silences.find(([a, b]) => b - a === run.pause_ms)!
    const at = (t: number) => stateAt(run, t, Infinity).recovery
    expect(at(from - 1)).toBeNull()
    let end = from
    for (const [i, step] of steps.entries()) {
      const { value, worst } = facts[`${series}-${name}-within-${step}`]!
      expect(at(end)).toBe(i)
      end += (value + (worst ?? value)) / 2
      expect(run.recovery![i]).toEqual({ step, min_ms: value, max_ms: worst ?? value, end_ms: end })
      expect(at(end - 0.5)).toBe(i)
    }
    expect(end).toBe(to)
    expect(at(to)).toBe(steps.length)
    expect(at(to + 1)).toBe(steps.length)
    expect(at(from)).toBe(0)
    expect([from - 1, from, from + 500, to - 1, to].map((t) => stateAt(run, t, Infinity).silent)).toEqual([null, 0, 500, to - from - 1, null])
  }
})
