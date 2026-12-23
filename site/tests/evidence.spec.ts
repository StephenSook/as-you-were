// The evidence page: flat, calm, and every number on it is a link to the line of the raw file that holds it.
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import type { Controls, Fact, Facts } from '../src/data/run.ts'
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

  // The rows of the chart: each one is an answer in the raw file.
  const rows = await page.locator('figure:has([data-run]) table.rows tbody tr').evaluateAll((all) =>
    all.map((tr) => [...tr.querySelectorAll('td.num')].map((td) => [td.textContent ?? '', td.querySelector('a')!.getAttribute('href')!])),
  )
  expect(rows.length).toBeGreaterThan(20)
  const raw = readFileSync(join(repo, 'site', 'tests', 'rounds', data.id, 'guest.jsonl'), 'utf8').split('\n')
  for (const [[time, href], [value]] of rows as [[string, string], [string, string]][]) {
    expect(href).toContain(`/blob/${data.kept}/site/tests/rounds/${data.id}/guest.jsonl#L`)
    const line = Number(href.split('#L')[1])
    expect(JSON.parse(raw[line - 1]!)).toMatchObject({ t_ms: Number(time.replaceAll(',', '')), count: Number(value.replaceAll(',', '')) })
  }

  // The rows of runs and controls: each one points into a file that is in the repository.
  for (const [id, fact] of Object.entries(facts())) {
    const [path, line] = fact.source_line.split(':') as [string, string]
    await expect(page.locator(`tr[data-fact="${id}"] td.num a`).first()).toHaveAttribute('href', new RegExp(`/blob/${fact.kept}/${path}#L${line}$`))
    expect(readFileSync(join(repo, path), 'utf8').split('\n').length).toBeGreaterThanOrEqual(Number(line))
  }
})

test('the chart says what it shows, and its range comes from the data by the rule', async ({ page, run }) => {
  const data = run('sample')
  const panics = data.events.filter((e) => e.step === 'panic')
  // The rule, fixed before the data: from 2 s before the first panic to 5 s after, lowest to highest count in that time.
  // A run with a crash sooner than that is in chart.test.ts.
  const from = panics[0]!.t_ms - 2000
  const to = panics[0]!.t_ms + 5000
  const inside = data.samples.filter(([t]) => t >= from && t <= to)
  const counts = inside.map(([, count]) => count)

  await page.goto('/evidence/')
  const chart = page.locator('svg.chart[data-run]')
  await expect(chart).toHaveAttribute('data-run', data.id)
  await expect(chart).toHaveAttribute('data-y0', String(Math.min(...counts)))
  await expect(chart).toHaveAttribute('data-y1', String(Math.max(...counts)))
  await expect(chart).toHaveAttribute('data-t0', String(from))
  await expect(chart).toHaveAttribute('data-t1', String(to))
  expect((await chart.locator('title').first().textContent())!.length).toBeGreaterThan(10)
  const desc = (await chart.locator('desc').textContent())!
  expect(desc).toContain(`${shown(data.pause_ms)} ms`)
  await expect(chart.locator('.panic')).toHaveCount(panics.length)
  await expect(page.locator('figure:has([data-run]) table.rows tbody tr')).toHaveCount(inside.length)
  // The line is not drawn through the silence: it has one piece before the pause and one after.
  expect(((await chart.locator('path.count').getAttribute('d')) ?? '').match(/M/g)?.length).toBe(2)
})

test('the control has its own chart, which says that it is one, and its line ends at the crash', async ({ page, run }) => {
  const controls = JSON.parse(readFileSync(join(dist, 'data', 'controls.json'), 'utf8')) as Controls
  const control = controls[facts()['control-plain']!.run]!
  expect(control.role).toBe('control')
  await page.goto('/evidence/')
  // One run and one control, and neither has the mark of the other.
  await expect(page.locator('svg.chart[data-run]')).toHaveCount(1)
  await expect(page.locator('svg.chart[data-control]')).toHaveCount(1)
  await expect(page.locator(`[data-run="${control.id}"]`)).toHaveCount(0)
  const figure = page.locator('figure:has([data-control])')
  await expect(figure.locator('svg')).toHaveAttribute('data-control', control.id)
  await expect(figure.locator('figcaption')).toContainText('Control')
  await expect(figure.locator('figcaption')).toContainText('It must fail, and it failed.')
  await expect(figure.locator('.silence')).toHaveCount(1)
  await expect(figure.locator('.note', { hasText: `no answer any more, for ${shown(control.silence.ms)} ms` })).toHaveCount(1)
  expect(((await figure.locator('path.count').getAttribute('d')) ?? '').match(/M/g)?.length).toBe(1)
  await expect(figure.locator('.value')).toHaveText([shown(control.samples.at(-1)![1])])

  // Both charts have the same scale, in time and in count, so that they can be compared.
  const span = async (of: string, axis: 't' | 'y') => {
    const el = page.locator(`svg.chart[${of}]`)
    return Number(await el.getAttribute(`data-${axis}1`)) - Number(await el.getAttribute(`data-${axis}0`))
  }
  for (const axis of ['t', 'y'] as const) expect(await span('data-control', axis), axis).toBe(await span('data-run', axis))
  expect(run('sample').id).not.toBe(control.id)
})

test('no page opens a control as a run', async ({ page }) => {
  const id = facts()['control-plain']!.run
  await page.goto(`/?run=${id}`)
  await expect(page.locator('[role="alert"]')).toContainText('could not be loaded')
  await expect(page.locator('.stage')).toHaveAttribute('data-run', 'sample')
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
