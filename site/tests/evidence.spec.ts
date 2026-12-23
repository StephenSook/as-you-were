// The evidence page: flat, calm, and every number on it is a link to the line of the raw file that holds it.
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import type { Fact, Facts } from '../src/data/run.ts'
import { factRow } from '../src/evidence/table.ts'
import { dist, expect, shown, test } from './serve.ts'

const repo = join(import.meta.dirname, '..', '..')
const facts = () => JSON.parse(readFileSync(join(dist, 'data', 'facts.json'), 'utf8')) as Facts

test('each number cell is a link to its line of a raw file, and that line holds the number', async ({ page, run }) => {
  const data = run('sample')
  await page.goto('/evidence/')
  const cells = page.locator('td.num')
  const count = await cells.count()
  expect(count).toBeGreaterThan(40)
  const hrefs = await cells.evaluateAll((all) => all.map((td) => td.querySelector('a')?.getAttribute('href') ?? ''))
  for (const href of hrefs) expect(href).toMatch(/^https:\/\/github\.com\/[^/]+\/[^/]+\/blob\/[0-9a-f]{40}\/.+#L\d+$/)

  // The rows of the chart: each one is a line of count.csv.
  const rows = await page.locator('table.rows tbody tr').evaluateAll((all) =>
    all.map((tr) => [...tr.querySelectorAll('td.num')].map((td) => [td.textContent ?? '', td.querySelector('a')!.getAttribute('href')!])),
  )
  expect(rows.length).toBeGreaterThan(20)
  const csv = readFileSync(join(repo, 'site', 'tests', 'rounds', data.id, 'count.csv'), 'utf8').split('\n')
  for (const [[time, href], [value]] of rows as [[string, string], [string, string]][]) {
    expect(href).toContain(`/blob/${data.commit}/site/tests/rounds/${data.id}/count.csv#L`)
    const line = Number(href.split('#L')[1])
    expect(csv[line - 1]).toBe(`${time.replaceAll(',', '')},${value.replaceAll(',', '')}`)
  }

  // The rows of runs and controls: each one points into a file that is in the repository.
  for (const [id, fact] of Object.entries(facts())) {
    const [path, line] = fact.source_line.split(':') as [string, string]
    await expect(page.locator(`tr[data-fact="${id}"] td.num a`).first()).toHaveAttribute('href', new RegExp(`/blob/${fact.commit}/${path}#L${line}$`))
    expect(readFileSync(join(repo, path), 'utf8').split('\n').length).toBeGreaterThanOrEqual(Number(line))
  }
})

test('the chart says what it shows, and its range comes from the data by the rule', async ({ page, run }) => {
  const data = run('sample')
  const panics = data.events.filter((e) => e.step === 'panic')
  // The rule, fixed before the data: from 2 s before the first panic to 5 s after, lowest to highest count in that time.
  const from = panics[0]!.t_ms - 2000
  const to = panics[0]!.t_ms + 5000
  const inside = data.samples.filter(([t]) => t >= from && t <= to)
  const counts = inside.map(([, count]) => count)

  await page.goto('/evidence/')
  const chart = page.locator('svg.chart')
  await expect(chart).toHaveAttribute('data-run', data.id)
  await expect(chart).toHaveAttribute('data-y0', String(Math.min(...counts)))
  await expect(chart).toHaveAttribute('data-y1', String(Math.max(...counts)))
  await expect(chart).toHaveAttribute('data-t0', String(from))
  await expect(chart).toHaveAttribute('data-t1', String(to))
  expect((await chart.locator('title').first().textContent())!.length).toBeGreaterThan(10)
  const desc = (await chart.locator('desc').textContent())!
  expect(desc).toContain(`${shown(data.pause_ms)} ms`)
  await expect(chart.locator('.panic')).toHaveCount(panics.length)
  await expect(page.locator('table.rows tbody tr')).toHaveCount(inside.length)
  // The line is not drawn through the silence: it has one piece before the pause and one after.
  expect(((await chart.locator('path.count').getAttribute('d')) ?? '').match(/M/g)?.length).toBe(2)
})

test('a control says "fails, as it must" exactly when the facts say that it failed', async ({ page }) => {
  await page.goto('/evidence/')
  const all = facts()
  expect(Object.values(all).filter((fact) => fact.must_fail).length).toBe(3)
  for (const [id, fact] of Object.entries(all)) {
    const row = page.locator(`tr[data-fact="${id}"]`)
    await expect(row).toHaveCount(1)
    const says = (await row.innerText()).includes('fails, as it must')
    expect(says, id).toBe(fact.must_fail === true && fact.value === 0)
  }
  // A control that passes is a broken control, and the row must say so. Planted, never on the page.
  const base: Fact = { ...all['control-plain']!, sample: false }
  expect(factRow('control-plain', { ...base, value: 0 }, 'r')).toContain('fails, as it must')
  expect(factRow('control-plain', { ...base, value: 1 }, 'r')).not.toContain('fails, as it must')
  expect(factRow('control-plain', { ...base, value: 1 }, 'r')).toContain('It must fail')
  expect(factRow('run-b', { ...base, must_fail: false, value: 0 }, 'r')).not.toContain('fails, as it must')
})
