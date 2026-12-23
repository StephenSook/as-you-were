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

test('every time that the road and its rail show is a time of the run', async ({ page, run }) => {
  const times = new Set(run('sample').events.map((e) => e.t_ms))
  await page.goto('/')
  const labels = await page.locator('.road [data-t]').evaluateAll((all) =>
    all.map((el) => ({ t: Number((el as HTMLElement).dataset.t), text: el.textContent ?? '' })),
  )
  expect(labels.length).toBeGreaterThanOrEqual(times.size)
  for (const label of labels) {
    expect(times.has(label.t)).toBe(true)
    expect(label.text).toContain(shown(label.t))
  }
})

test('what happened is said once for each step, over one lane for each server', async ({ page, run }) => {
  const names = [...new Set(run('sample').events.map((e) => e.step))]
  await page.goto('/')
  const steps = page.locator('.road ol.steps > li')
  await expect(steps).toHaveCount(names.length)
  for (const [i, step] of (await steps.all()).entries()) {
    await expect(step).toHaveAttribute('data-step', names[i]!)
    const statement = ((await step.locator('h3').textContent()) ?? '').trim()
    expect(statement).not.toBe('')
    const servers = await step.locator('ol.events > li').evaluateAll((all) => all.map((el) => (el as HTMLElement).dataset.server))
    expect(new Set(servers).size).toBe(servers.length)
    for (const lane of await step.locator('ol.events > li').all()) await expect(lane).not.toContainText(statement)
  }
})

// The ground lies away from the reader, so a letter on it is smaller on the screen than its style says.
for (const size of [{ width: 1920, height: 1080 }, { width: 1440, height: 900 }, { width: 1280, height: 720 }, { width: 768, height: 1024 }, { width: 390, height: 844 }, { width: 360, height: 740 }])
  test(`at ${size.width} x ${size.height} the rows that are read are 16 px on the screen or more, and none is cut off`, async ({ page }) => {
    await page.setViewportSize(size)
    await page.goto('/')
    await expect(page.locator('.crash')).toBeEnabled()
    const links = page.locator('nav.rail a')
    for (let i = 0; i < (await links.count()); i++) {
      await page.evaluate((n) => (document.querySelectorAll('nav.rail a')[n] as HTMLElement).click(), i)
      // The drive has ended when the scroll has been still for a while.
      await page.evaluate(async () => {
        for (let y = -1, since = performance.now(); performance.now() - since < 400; await new Promise(requestAnimationFrame))
          if (scrollY !== y) [y, since] = [scrollY, performance.now()]
      })
      const rows = await page.evaluate(() => {
        const feet = document.querySelector('.server > .bar')!.getBoundingClientRect().bottom
        // What is read lies in the lower half of the ground in front of the servers.
        const from = feet + (innerHeight - feet) * 0.5
        return [...document.querySelectorAll<HTMLElement>('.road .events :is(.t, .who, code, a)')].flatMap((el) => {
          const box = el.getBoundingClientRect()
          if (box.top < from || box.bottom > innerHeight) return []
          return [{ text: el.innerText, left: box.left, right: box.right, size: (parseFloat(getComputedStyle(el).fontSize) * box.height) / el.offsetHeight }]
        })
      })
      expect(rows.length).toBeGreaterThan(2)
      for (const row of rows) {
        expect(row.size, row.text).toBeGreaterThanOrEqual(16)
        expect(row.left, row.text).toBeGreaterThanOrEqual(0)
        expect(row.right, row.text).toBeLessThanOrEqual(size.width)
      }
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
