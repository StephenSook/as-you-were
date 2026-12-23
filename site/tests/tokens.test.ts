import { execFileSync, spawnSync } from 'node:child_process'
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { expect, test } from '@playwright/test'
import { contrast, css, underMin, type Tokens } from '../scripts/tokens.ts'

const file = join(import.meta.dirname, '..', 'tokens', 'tokens.json')
const tokens = JSON.parse(readFileSync(file, 'utf8')) as Tokens
const script = join(import.meta.dirname, '..', 'scripts', 'tokens.ts')

test('contrast is the measured one', () => {
  expect(contrast('#06212B', '#EDF6F3').toFixed(2)).toBe('15.14')
  expect(contrast('#EDF6F3', '#17B5A6').toFixed(2)).toBe('2.33')
})

test('every pair reaches its minimum', () => {
  const bad = underMin(tokens)
  console.log(`pairs checked: ${tokens.pairs.length}, under min: ${bad.length}`)
  expect(tokens.pairs.length).toBe(12)
  for (const pair of tokens.pairs) expect([3, 4.5]).toContain(pair.min)
  expect(bad).toEqual([])
})

test('a planted pair of frost on teal is refused', () => {
  const planted: Tokens = { ...tokens, pairs: [...tokens.pairs, { text: 'frost', ground: 'teal', min: 4.5 }] }
  expect(underMin(planted).map((p) => `${p.text} on ${p.ground}`)).toEqual(['frost on teal'])

  const dir = mkdtempSync(join(tmpdir(), 'tokens-'))
  const plantedFile = join(dir, 'tokens.json')
  writeFileSync(plantedFile, JSON.stringify(planted))
  const run = spawnSync(process.execPath, [script, '--check', '--tokens', plantedFile], { encoding: 'utf8' })
  expect(run.status).toBe(1)
  expect(run.stderr).toContain('frost on teal')
})

test('the committed style sheet is the generated one', () => {
  const sheet = readFileSync(join(import.meta.dirname, '..', 'src', 'styles', 'tokens.css'), 'utf8')
  expect(sheet).toBe(css(tokens))
  execFileSync(process.execPath, [script, '--check'])
})
