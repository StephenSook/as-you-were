// The road: the same run as a list, one item for each event, each with its line of the raw file.
// The build writes it into the page, so it is there without scripts.
import { expect, shown, test } from './serve.ts'

test('one item for each event, in the run\'s order, with its time and its line', async ({ page, run }) => {
  const data = run('sample')
  await page.goto('/')
  const items = page.locator('.road ol.events > li')
  await expect(items).toHaveCount(data.events.length)
  for (const [i, e] of data.events.entries()) {
    const item = items.nth(i)
    await expect(item).toHaveAttribute('data-step', e.step)
    await expect(item).toContainText(`${shown(e.t_ms)} ms`)
    await expect(item).toContainText(e.text)
  }
})

test('each item links to its line of the raw file at the run\'s commit', async ({ page, run }) => {
  const data = run('sample')
  await page.goto('/')
  const links = page.locator('.road ol.events > li a')
  await expect(links).toHaveCount(data.events.length)
  for (const [i, e] of data.events.entries()) {
    const href = (await links.nth(i).getAttribute('href'))!
    expect(href.startsWith('https://github.com/')).toBe(true)
    expect(href.endsWith(`/blob/${data.commit}/site/tests/rounds/${data.id}/${e.file}#L${e.line}`)).toBe(true)
  }
})

test('each label of the ruler is a time of the run', async ({ page, run }) => {
  const times = new Set(run('sample').events.map((e) => e.t_ms))
  await page.goto('/')
  const labels = await page.locator('.ruler [data-t]').evaluateAll((all) =>
    all.map((el) => ({ t: Number((el as HTMLElement).dataset.t), text: el.textContent ?? '' })),
  )
  expect(labels.length).toBeGreaterThanOrEqual(2)
  for (const label of labels) {
    expect(times.has(label.t)).toBe(true)
    expect(label.text).toContain(shown(label.t))
  }
})

test('the rail leads to each step of the run, and nothing hidden can take the focus', async ({ page, run }) => {
  const steps = [...new Set(run('sample').events.map((e) => e.step))]
  await page.goto('/')
  const links = page.locator('nav.rail a')
  await expect(links).toHaveCount(steps.length)
  for (const link of await links.all()) {
    const href = (await link.getAttribute('href'))!
    expect(href.startsWith('#')).toBe(true)
    await expect(page.locator(`.road ol.events > li[id="${href.slice(1)}"]`)).toHaveCount(1)
  }
  const hidden = page.locator('[aria-hidden="true"] :is(a[href], button, input, select, textarea, summary, [tabindex])')
  await expect(hidden).toHaveCount(0)
  expect(await page.locator('[aria-hidden="true"]').count()).toBeGreaterThan(0)
})
