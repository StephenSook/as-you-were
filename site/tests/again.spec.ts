// The result comes soon after the answer, while the replay goes on behind it, and its button plays the crash once more.
import { span } from '../src/stage/render.ts'
import { aroundPause, expect, openAt, recorded, shown, test } from './serve.ts'

test.use({ built: recorded })
test.skip(!!process.env.BASE, 'BASE names one built page, and it is the other one')

const words = { 'real-hundred': 'Crash it again', three: 'Crash all three again', real: 'Crash it again', one: 'Crash it again' }
const screens = [[1920, 1080], [1440, 900], [1366, 768], [1280, 720], [1152, 720], [1100, 700], [1024, 768], [932, 430], [844, 390], [768, 1024], [700, 500], [641, 900], [414, 896], [390, 844], [375, 667], [360, 740], [320, 568]] as const

for (const id of ['real-hundred', 'three', 'real', 'one'] as const)
  test(`${id}: the result can be read a moment after the answer, and its button plays the crash again`, async ({ page, run }) => {
    const data = run(id)
    const { from, last } = span(data)
    const { before, after } = aroundPause(data)
    // Each server that has a machine runs one again by then.
    const back = Math.max(...data.events.filter((e) => e.step === 'machine_runs').map((e) => e.t_ms))
    const count = async () => Number((await page.locator('.count').innerText()).replaceAll(',', ''))
    const [result, button, again] = [page.locator('.after'), page.locator('.crash'), page.locator('.after .again')]
    await openAt(page, `/?run=${id}`)
    await expect(again).toBeHidden()
    await button.press('Enter')
    for (const round of ['first', 'second']) {
      await expect(result, round).toBeHidden()
      await expect(button, round).toHaveText(new RegExp(`^Waiting for answer ${shown(after)} `))
      const wait = round === 'first' ? 0 : 600
      await page.clock.runFor(back - from + wait - 50)
      expect(await count(), round).toBeGreaterThanOrEqual(before)
      await page.clock.runFor(1450)
      await expect(result, `${round}, before its time`).toBeHidden()
      await expect(button, round).toHaveText(new RegExp(`^Answer ${shown(after)} after `))
      await page.clock.runFor(150)
      await expect(result, round).toBeVisible()
      await expect(button, round).toBeHidden()
      await expect(page.locator('.label'), round).toContainText(`irst counted run`)
      await expect(page.locator('.label'), round).toContainText(`answer ${shown(after)} after ${shown(data.pause_ms)} ms.`)
      // The replay has not ended: the count goes on under the eyes of the reader.
      const now = await count()
      expect(now, round).toBeLessThan(last)
      await page.clock.runFor(1000)
      expect(await count(), round).toBeGreaterThan(now)
      await expect(again).toHaveText(words[id])
      if (round === 'second') break
      // Once in the middle of it, by hand. Every server stands again before it falls.
      await again.press('Enter')
      await page.clock.runFor(50)
      expect(await count()).toBeLessThanOrEqual(before)
      await expect(page.locator('.server[data-state="running"]')).toHaveCount(data.servers)
      // The button that was pressed has gone with the result, and the focus is on the one that says what is waited for.
      await expect(button).toBeFocused()
    }
    // And once at the end of it.
    await page.clock.runFor(data.samples.at(-1)![0])
    expect(await count()).toBe(last)
    await expect(page.locator('.stage')).toHaveAttribute('data-played', '')
    await again.click()
    await page.clock.runFor(1200)
    await expect(page.locator('.server[data-state="down"]').first()).toBeAttached()
    await expect(page.locator('.stage')).not.toHaveAttribute('data-played')
    await expect(result).toBeHidden()
    expect(await count()).toBe(before)
  })

test('after a moment held by hand the run plays on, and the result comes at its own time', async ({ page, run }) => {
  const data = run('real-hundred')
  const [from, to] = data.silences[0]!
  await openAt(page, '/#silence', '.tape input')
  await page.locator('.moment button').click()
  await page.clock.runFor(to - (from + to) / 2 + 1400)
  await expect(page.locator('.after')).toBeHidden()
  await page.clock.runFor(200)
  await expect(page.locator('.after')).toBeVisible()
  // The hand takes the run again: then what holds at that moment stands there.
  await page.evaluate(() => (location.hash = '#answer'))
  await expect(page.locator('.moment')).toBeVisible()
  await expect(page.locator('.after')).toBeHidden()
})

for (const path of ['/', '/?run=three'])
  test(`${path}: the button of the result lies in its slab, clear of the words, on every screen`, async ({ page }) => {
    await openAt(page, path)
    await page.locator('.crash').click()
    await page.clock.runFor(30_000)
    for (const [width, height] of screens) {
      await page.setViewportSize({ width, height })
      const { slab, words, button, label } = await page.evaluate(() => {
        const box = (el: Element | Range) => (({ left, right, top, bottom }) => ({ left, right, top, bottom }))(el.getBoundingClientRect())
        const text = (what: string) => {
          const range = document.createRange()
          range.selectNodeContents(document.querySelector(what)!)
          return box(range)
        }
        return { slab: box(document.querySelector('.after')!), words: text('.after p'), button: box(document.querySelector('.again')!), label: text('.again') }
      })
      const at = `${path} at ${width} x ${height}: ${JSON.stringify({ slab, words, button, label })}`
      // By the style sheet two of these stand exactly at their limit: 6 px beside the button, and the words down to the foot of the slab.
      // Firefox rounds each edge on its own, so there they miss it by up to 0.00005 px. That is allowed, and no more than 0.01 px is.
      const rounding = 0.01
      expect.soft(slab.left, at).toBeGreaterThanOrEqual(8)
      expect.soft(slab.right, at).toBeLessThanOrEqual(width - 8)
      expect.soft(button.left - words.right, at).toBeGreaterThanOrEqual(6)
      expect.soft(slab.right - button.right, at).toBeGreaterThanOrEqual(6 - rounding)
      expect.soft(Math.min(button.top - slab.top, slab.bottom - button.bottom), at).toBeGreaterThanOrEqual(6)
      expect.soft(button.bottom - button.top, at).toBeGreaterThanOrEqual(44)
      expect.soft([label.left - button.left, button.right - label.right, label.top - button.top, button.bottom - label.bottom].every((room) => room >= 3), at).toBe(true)
      expect.soft(words.bottom, at).toBeLessThanOrEqual(slab.bottom + rounding)
    }
  })

test('without scripts nothing can be played again, and no button says so', async ({ browser, baseURL }) => {
  const context = await browser.newContext({ baseURL, javaScriptEnabled: false })
  const page = await context.newPage()
  await page.goto('/')
  await expect(page.locator('.after')).toBeVisible()
  await expect(page.locator('.again')).toHaveCount(1)
  await expect(page.locator('.again')).toBeHidden()
  await context.close()
})
