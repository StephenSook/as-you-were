// The tilt: one element, marked data-tilt, lies flat at the top of the page and tips back as the page scrolls.
// Two screens of scroll are enough to finish the move. Its angle is the one in tokens/tokens.json.
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import type { Page } from '@playwright/test'
import { expect, openAt, still, test } from './serve.ts'

const motion = (JSON.parse(readFileSync(join(import.meta.dirname, '..', 'tokens', 'tokens.json'), 'utf8')) as { motion: Record<string, string> }).motion
const degrees = (name: string) => parseFloat(motion[name]!)

// How far the marked element is tipped back, in degrees. null: nothing is marked.
const tipped = (page: Page) =>
  page.evaluate(() => {
    const el = document.querySelector('[data-tilt]')
    if (!el) return null
    const m = new DOMMatrixReadOnly(getComputedStyle(el).transform)
    return (Math.atan2(m.m23, m.m22) * 180) / Math.PI
  })

async function scrollTo(page: Page, screens: number): Promise<void> {
  await page.evaluate((n) => window.scrollTo(0, n * innerHeight), screens)
  // The move may lag behind the scroll and may finish by itself.
  await still(page)
  await page.waitForTimeout(400)
}

// True when no element around the first event of the road is turned in space.
const plain = (page: Page) =>
  page.evaluate(() => {
    for (let el: Element | null = document.querySelector('.road ol.events > li'); el; el = el.parentElement) {
      const m = new DOMMatrixReadOnly(getComputedStyle(el).transform)
      if (!m.is2D) return false
    }
    return true
  })

test('the stage is flat at the top, tipped back by the token angle after two screens, and flat again at the top', async ({ page }) => {
  await page.goto('/')
  await expect(page.locator('.crash')).toBeEnabled()
  expect(await tipped(page)).not.toBeNull()
  expect(Math.abs((await tipped(page))!)).toBeLessThan(0.5)
  await scrollTo(page, 2)
  expect(Math.abs((await tipped(page))! - degrees('tilt'))).toBeLessThanOrEqual(1)
  await scrollTo(page, 3)
  expect(Math.abs((await tipped(page))! - degrees('tilt'))).toBeLessThanOrEqual(1)
  await scrollTo(page, 0)
  expect(Math.abs((await tipped(page))!)).toBeLessThan(0.5)
})

test('the scene does not go away with the page: count and servers stay in the upper part of the screen', async ({ page }) => {
  for (const size of [{ width: 1440, height: 900 }, { width: 390, height: 844 }]) {
    await page.setViewportSize(size)
    await page.goto('/')
    await expect(page.locator('.crash')).toBeEnabled()
    const places: string[] = []
    for (const screens of [1.2, 2, 3]) {
      await scrollTo(page, screens)
      const count = (await page.locator('.count').boundingBox())!
      const feet = (await page.locator('.server > .bar').first().boundingBox())!
      expect(count.y).toBeGreaterThan(0)
      expect(feet.y + feet.height).toBeLessThan(size.height * 0.6)
      expect(feet.height).toBeGreaterThan(60)
      places.push([count.y, feet.x, feet.y].map((n) => Math.round(n)).join(' '))
    }
    // It stands: the road moves under it.
    expect(new Set(places).size).toBe(1)
  }
})

// A little after the run the page lifts once to show that there is a road. That is when a visitor goes for the arrow.
for (const [width, height] of [[1280, 720], [768, 1024], [360, 740]] as const)
  test(`at ${width} x ${height} nothing lies over the arrow while the page lifts to show the road`, async ({ page }) => {
    await page.setViewportSize({ width, height })
    await openAt(page, '/?run=one')
    await page.locator('.crash').click()
    await expect(async () => {
      await page.clock.runFor(200)
      await expect(page.locator('.stage[data-played]')).toBeAttached({ timeout: 50 })
    }).toPass({ timeout: 25_000, intervals: [0] })
    let lifted = 0
    const over = new Set<string>()
    for (let i = 0; i < 50; i++) {
      await page.clock.runFor(50)
      const { tipped, top } = await page.evaluate(() => {
        const arrow = document.querySelector('.down')!
        const { x, y, width, height } = arrow.getBoundingClientRect()
        const top = document.elementFromPoint(x + width / 2, y + height / 2)
        return { tipped: document.documentElement.classList.contains('tipped'), top: arrow.contains(top) ? '' : (top?.closest('[class]')?.getAttribute('class') ?? 'nothing') }
      })
      if (tipped) lifted++
      if (top) over.add(top)
    }
    expect(lifted).toBeGreaterThan(5)
    expect([...over]).toEqual([])
  })

test('on a phone the angle is the smaller one', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/')
  await expect(page.locator('.crash')).toBeEnabled()
  expect(await tipped(page)).not.toBeNull()
  await scrollTo(page, 2)
  expect(Math.abs((await tipped(page))! - degrees('tilt-phone'))).toBeLessThanOrEqual(1)
})

// The page stands still behind the scroll, so what lies under the edge of a low screen would never be seen.
for (const path of ['/', '/?run=real'])
  for (const [width, height] of [[1366, 600], [1280, 577], [390, 620], [360, 600], [320, 568]] as const)
    test(`on a low screen of ${width} x ${height} the first scroll brings up the foot of the stage, and it stays, ${path}`, async ({ page }) => {
      await page.setViewportSize({ width, height })
      await page.goto(path)
      await expect(page.locator('html.space[data-loader="done"] .crash')).toBeEnabled({ timeout: 10_000 })
      // The button is there without any scroll.
      await expect(page.locator('.crash')).toBeInViewport({ ratio: 1 })
      const hidden = await page.locator('.stage').evaluate((stage) => (stage as HTMLElement).offsetHeight - innerHeight)
      expect(hidden).toBeGreaterThan(0)
      await page.mouse.move(width / 2, height / 2)
      await page.mouse.wheel(0, hidden)
      // Longer than the rest after which the page finishes a move that has begun.
      await page.waitForTimeout(1500)
      expect(Math.abs((await tipped(page))!)).toBeLessThan(0.01)
      for (const what of ['.stage .label', '.stage .down']) {
        await expect(page.locator(what)).toBeInViewport({ ratio: 1 })
        expect(await page.locator(what).evaluate((el) => {
          const { x, y, width, height } = el.getBoundingClientRect()
          return el.contains(document.elementFromPoint(x + width / 2, y + height / 2)) && getComputedStyle(el).opacity === '1'
        }), what).toBe(true)
      }
      // And the arrow leads to the road from there.
      await page.locator('.down').click()
      await still(page)
      expect(Math.abs((await tipped(page))! - degrees(width < 641 ? 'tilt-phone' : 'tilt'))).toBeLessThanOrEqual(1)
      expect(await page.locator('.world').evaluate((world) => parseFloat(getComputedStyle(world).translate.split(' ')[1] ?? '0'))).toBeCloseTo(0, 0)
    })

test('one screen of scroll and a rest finish the move', async ({ page }) => {
  await page.goto('/')
  await expect(page.locator('.crash')).toBeEnabled()
  await page.mouse.move(700, 450)
  await page.mouse.wheel(0, 300)
  await page.waitForTimeout(1500)
  const angle = await tipped(page)
  expect(angle).not.toBeNull()
  // Never left half way: either back to flat or all the way down.
  expect(Math.abs(angle!) < 0.5 || Math.abs(angle! - degrees('tilt')) <= 1).toBe(true)
})

// The build writes a time of 110ms as .11s. A script that read it as 0.11 ms once threw the page back to flat between two frames.
test('while the page scrolls the tilt grows evenly: no frame throws it back', async ({ page }) => {
  // The test moves the clock of the page, so no frame is missed, however slow the browser is.
  await page.clock.install({ time: 0 })
  await page.goto('/')
  await page.clock.pauseAt(60_000)
  await expect(page.locator('.crash')).toBeEnabled()
  const looks = page.evaluate(async () => {
    const el = document.querySelector('[data-tilt]')!
    const looks: { angle: number; scroll: number }[] = []
    const until = performance.now() + 1600
    while (performance.now() < until) {
      await new Promise(requestAnimationFrame)
      const m = new DOMMatrixReadOnly(getComputedStyle(el).transform)
      looks.push({ angle: (Math.atan2(m.m23, m.m22) * 180) / Math.PI, scroll: scrollY })
    }
    return looks
  })
  await page.mouse.move(700, 450)
  for (let i = 0; i < 12; i++) {
    await page.mouse.wheel(0, 50)
    await page.clock.runFor(40)
  }
  await page.clock.runFor(1200)
  const seen = await looks
  expect(seen.length).toBeGreaterThan(80)
  expect(Math.max(...seen.map((look) => look.angle))).toBeGreaterThan(degrees('tilt') - 1)
  const back = seen.filter((look, i) => i > 0 && look.scroll >= seen[i - 1]!.scroll && look.angle < seen[i - 1]!.angle - 0.5)
  expect(back).toEqual([])
  // The page lags behind the scroll, so the tilt takes many frames and never one.
  expect(new Set(seen.map((look) => Math.round(look.angle))).size).toBeGreaterThan(15)
})

// The browser jumps to the anchor of an address by itself, and scrolls whatever it can. The scene must not go with it.
test('a link to an event opens at that event, and the scene stands where it always stands', async ({ page, run }) => {
  await page.goto('/')
  await expect(page.locator('.crash')).toBeEnabled()
  await scrollTo(page, 2)
  const usual = (await page.locator('.server > .bar').first().boundingBox())!
  for (const e of run('three').events.filter((e) => e.server === 1)) {
    await page.goto('about:blank')
    await page.goto(`/#at-${e.t_ms}-1-${e.step}`)
    await expect(page.locator('.crash')).toBeEnabled()
    await page.waitForTimeout(900)
    await expect(page.locator('.road .step[data-now]')).toHaveAttribute('data-step', e.step)
    const bar = (await page.locator('.server > .bar').first().boundingBox())!
    expect(Math.abs(bar.y - usual.y), e.step).toBeLessThan(2)
    expect(await page.locator('.world').evaluate((el) => el.scrollTop)).toBe(0)
  }
})

test('letters that come late change no place on the road', async ({ page, browser, baseURL }) => {
  const places = (on: Page) => on.evaluate(() => [...document.querySelectorAll<HTMLElement>('.road .step')].map((el) => Math.round(parseFloat(el.style.top))))
  await page.goto('/')
  await expect(page.locator('.crash')).toBeEnabled()
  await page.evaluate(() => document.fonts.ready)
  await page.waitForTimeout(400)
  const usual = await places(page)
  const context = await browser.newContext({ baseURL: baseURL!, viewport: { width: 1440, height: 900 } })
  const slow = await context.newPage()
  await slow.route('**/*.woff2', async (route) => {
    await new Promise((done) => setTimeout(done, 2500))
    await route.continue()
  })
  await slow.goto('/')
  await expect(slow.locator('.crash')).toBeEnabled({ timeout: 10_000 })
  await slow.waitForTimeout(3500)
  expect(await slow.evaluate(() => document.fonts.status)).toBe('loaded')
  expect(await places(slow)).toEqual(usual)
  await context.close()
})

test('with reduced motion nothing tips: the run is a plain list', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.goto('/')
  await expect(page.locator('.crash')).toBeEnabled()
  await scrollTo(page, 2)
  expect(Math.abs((await tipped(page)) ?? 0)).toBeLessThan(0.5)
  expect(await plain(page)).toBe(true)
  await expect(page.locator('.road ol.events > li').first()).toBeVisible()
})

test('without scripts nothing tips either, and every event can be read', async ({ browser, baseURL, run }) => {
  const context = await browser.newContext({ javaScriptEnabled: false, baseURL })
  const page = await context.newPage()
  await page.goto('/')
  expect(await plain(page)).toBe(true)
  const events = page.locator('.road ol.events > li')
  await expect(events).toHaveCount(run('three').events.length)
  for (const event of await events.all()) {
    await event.scrollIntoViewIfNeeded()
    await expect(event).toBeVisible()
  }
  await context.close()
})
