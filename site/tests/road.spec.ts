// The road: the same run as a list, one item for each event, each with its line of the raw file.
// The build writes it into the page, so it is there without scripts.
import type { Page } from '@playwright/test'
import type { Watched } from '../src/data/run.ts'
import { aroundPause, emptiest, expect, shown, still, test } from './serve.ts'

test('one item for each event, in the run\'s order, with its time and its line', async ({ page, run }) => {
  const data = run('three')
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

test('each item links to its line of the raw file at the commit that holds it', async ({ page, run }) => {
  const data = run('three')
  await page.goto('/')
  const links = page.locator('.road ol.events > li a')
  await expect(links).toHaveCount(data.events.length)
  for (const [i, e] of data.events.entries()) {
    const href = (await links.nth(i).getAttribute('href'))!
    expect(href.startsWith('https://github.com/')).toBe(true)
    expect(href.endsWith(`/blob/${data.kept}/${data.folder}/${e.file}#L${e.line}`)).toBe(true)
  }
})

test('every time that the road and its rail show is a time of the run', async ({ page, run }) => {
  const times = new Set(run('three').events.map((e) => e.t_ms))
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
  const names = [...new Set(run('three').events.map((e) => e.step))]
  await page.goto('/')
  // As a plain list, so that no place on the screen comes from the depth.
  await page.addStyleTag({ content: '.road * { transform: none !important }' })
  const places: number[][] = []
  const steps = page.locator('.road ol.steps > li.step')
  await expect(steps).toHaveCount(names.length)
  for (const [i, step] of (await steps.all()).entries()) {
    await expect(step).toHaveAttribute('data-step', names[i]!)
    const statement = ((await step.locator('h3').textContent()) ?? '').trim()
    expect(statement).not.toBe('')
    const lanes = await step.locator('ol.events > li').evaluateAll((all) => all.map((el) => ({ server: Number((el as HTMLElement).dataset.server), left: el.getBoundingClientRect().left })))
    expect(new Set(lanes.map(({ server }) => server)).size).toBe(lanes.length)
    // A server keeps its lane, also when another one did not take this step.
    for (const { server, left } of lanes) (places[server] ??= []).push(left)
    for (const lane of await step.locator('ol.events > li').all()) await expect(lane).not.toContainText(statement)
  }
  const each = places.filter(Boolean).map((lefts) => [...new Set(lefts.map(Math.round))])
  expect(each.map((lefts) => lefts.length)).toEqual([1, 1, 1])
  // Server 1 has the lane on the left, and each next one lies a good way further to the right.
  const [one, two, three] = each.map(([left]) => left!)
  expect(two! - one!).toBeGreaterThan(100)
  expect(three! - two!).toBeGreaterThan(100)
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
      await still(page)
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

// How far each word of the step that is read leans on the screen, in degrees.
const leansOf = (page: Page) =>
  page.evaluate(() =>
    [...document.querySelectorAll<HTMLElement>('.road .step[data-now] :is(h3 .w, .events > li)')].flatMap((el) => {
      // Two marks, one over the other, at the left edge and at the right edge.
      return ['left', 'right'].map((edge) => {
        const [top, bottom] = ['top:0', 'top:24px'].map((place) => {
          const mark = document.createElement('i')
          mark.style.cssText = `position:absolute;${edge}:0;${place};width:0;height:0`
          const old = el.style.position
          if (getComputedStyle(el).position === 'static') el.style.position = 'relative'
          el.append(mark)
          const box = mark.getBoundingClientRect()
          mark.remove()
          el.style.position = old
          return box
        })
        return { text: el.textContent!.trim().slice(0, 20), edge, lean: (Math.atan2(bottom!.x - top!.x, bottom!.y - top!.y) * 180) / Math.PI }
      })
    }),
  )

// Lines on a road lean towards the point where they meet. The letters are set against it.
for (const size of [{ width: 1440, height: 900 }, { width: 390, height: 844 }])
  test(`at ${size.width} x ${size.height} the letters of the road stand upright on the screen, within 6 degrees`, async ({ page }) => {
    await page.setViewportSize(size)
    await page.goto('/#' + (await (await page.request.get('/')).text()).match(/id="(at-[^"]+)"/)![1])
    await expect(page.locator('.crash')).toBeEnabled()
    await still(page)
    // Once as the page opens, and once after the window had another size: then the road is laid anew under a reader who is on it.
    for (const when of ['opened', 'resized']) {
      if (when === 'resized') {
        await page.setViewportSize({ width: size.width - 40, height: size.height })
        await still(page)
        await page.setViewportSize(size)
        await still(page)
      }
      const leans = await leansOf(page)
      expect(leans.length).toBeGreaterThan(8)
      for (const { text, edge, lean } of leans) expect(Math.abs(lean), `${when}: ${edge} edge of ${text}`).toBeLessThan(6)
    }
  })

// After the last event only the count runs on. That road is short, and it ends with the result: mine, and the one of virtax alone.
for (const id of ['three', 'one'])
  for (const size of [{ width: 1440, height: 900 }, { width: 1280, height: 720 }, { width: 390, height: 844 }])
    test(`${id} at ${size.width} x ${size.height}: from the last event to the end of the road is one screen at most`, async ({ page, run }) => {
      const data = run(id)
      await page.setViewportSize(size)
      await page.goto(`/?run=${id}`)
      await page.waitForFunction(() => document.documentElement.classList.contains('space') && !document.documentElement.dataset.loader?.includes('play'))
      await page.evaluate(() => document.querySelector<HTMLAnchorElement>('.rail li:last-child a')!.click())
      await page.waitForTimeout(1000)
      await still(page)
      const left = await page.evaluate(() => (document.documentElement.scrollHeight - innerHeight - scrollY) / innerHeight)
      expect(left).toBeGreaterThan(0)
      expect(left).toBeLessThanOrEqual(1)
      await page.evaluate(() => scrollTo(0, document.documentElement.scrollHeight))
      await still(page)
      const watched = run('kubernetes') as unknown as Watched
      await expect(page.locator('.close p:visible')).toHaveText([
        id === 'one' ? `It went on ${data.went_on.value} of ${data.of.value} times.` : `${data.went_on.value} of ${data.of.value} machines went on, in ${data.rounds.value} run${data.rounds.value === 1 ? '' : 's'}.`,
        `Plain virtax v0.1.19: ${data.plain.went_on.value} of ${data.plain.of.value}.`,
        ...(size.width < 1100 ? [`On virtual servers a small Kubernetes saw no change in ${watched.unchanged.value} of ${watched.of.value} crashes, with virtax alone in ${watched.plain.unchanged.value} of ${watched.plain.of.value}.`] : []),
        'Each mark is one answer. See the proof, or count a hundred crashes.',
      ])
      // One dash for each answer. The ones of virtax alone end at the crash.
      const dashes = page.locator('.close .dashes')
      await expect(dashes).toHaveCount(2)
      const last = shown(data.plain.samples.at(-1)![1])
      await expect(dashes.nth(1)).toHaveAttribute('aria-label', `Answers of the machine around the crash. ${last} is the last one before it, and no other one comes.`)
      const { before, after } = aroundPause(data)
      await expect(dashes.nth(0)).toHaveAttribute('aria-label', `Answers of the machine around the crash. ${shown(before)} is the last one before it, and ${shown(after)} the next one after it.`)
      // All of it is on the screen at once, below the servers. Measured by its box: the share that WebKit gives for something in space is wrong.
      const feet = await page.locator('.server > .bar').first().evaluate((el) => el.getBoundingClientRect().bottom)
      const rail = size.width < 900 ? (await page.locator('.rail').boundingBox())!.y : size.height
      for (const part of await page.locator(':is(.close > *, .close a):visible').all()) {
        const line = (await part.boundingBox())!
        expect(line.x).toBeGreaterThanOrEqual(0)
        expect(line.x + line.width).toBeLessThanOrEqual(size.width)
        expect(line.y).toBeGreaterThan(feet)
        expect(line.y + line.height).toBeLessThanOrEqual(rail)
      }
      // The scene has then come to the last count of the run.
      await expect(page.locator('.count')).toHaveText(shown(data.samples.at(-1)![1]))
    })

// The count stands in the pause, and that is what the page is about. The road says how long it was, in the pause itself.
test('between the last step before the pause and the first one after it the road says how long no answer came', async ({ page, run }) => {
  for (const id of ['three', 'real', 'one']) {
    const { pause_ms, silences, events } = run(id)
    const [from, to] = silences.find(([a, b]) => b - a === pause_ms)!
    await page.goto(`/?run=${id}`)
    await expect(page.locator('.stage')).toHaveAttribute('data-run', id)
    const silence = page.locator('.road ol.steps > li.silence')
    await expect(silence).toHaveText(`No answer for ${shown(pause_ms)} ms.`)
    const [before, after] = await silence.evaluate((el) => [el.previousElementSibling, el.nextElementSibling].map((step) => [...step!.querySelectorAll<HTMLElement>('[data-t]')].map(({ dataset }) => Number(dataset.t))))
    expect(Math.min(...before!)).toBeLessThan(to)
    expect(Math.min(...after!), 'the machines run at the first answer').toBeGreaterThanOrEqual(to - 1)
    expect(events.some(({ t_ms }) => t_ms >= from - 1 && t_ms < to)).toBe(true)
  }
})

for (const id of ['three', 'real', 'one'])
  for (const size of [{ width: 1440, height: 900 }, { width: 768, height: 1024 }, { width: 390, height: 844 }])
    test(`${id} at ${size.width} x ${size.height}: nowhere on the road is more than a third of a screen without a word`, async ({ page }) => {
      const { screens, from } = await emptiest(page, `/?run=${id}`, size)
      expect(screens, `it begins at ${from}`).toBeLessThanOrEqual(1 / 3)
    })

test('the rail leads to each step of the run, and nothing hidden can take the focus', async ({ page, run }) => {
  const steps = [...new Set(run('three').events.map((e) => e.step))]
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
