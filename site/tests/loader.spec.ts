// The entrance of the page. The page itself says when it plays: <html data-loader="playing">, then "done".
// A script sets both, so a page without scripts never has them.
import type { Page } from '@playwright/test'
import { expect, shown, test } from './serve.ts'

type Seen = { playing?: number; done?: number; key?: number }

// Notes the moment of each state on the page's own clock, from before the first script of the page.
async function watch(page: Page): Promise<void> {
  await page.addInitScript(() => {
    const seen: Record<string, number> = {}
    Object.assign(window, { loaderSeen: seen })
    const note = () => {
      const state = document.documentElement?.dataset.loader
      if (state && !(state in seen)) seen[state] = performance.now()
    }
    new MutationObserver(note).observe(document, { attributes: true, subtree: true, attributeFilter: ['data-loader'] })
    document.addEventListener('DOMContentLoaded', note)
    addEventListener('keydown', () => (seen.key ??= performance.now()), true)
  })
}

const seen = (page: Page) => page.evaluate(() => (window as unknown as { loaderSeen: Seen }).loaderSeen)
const state = (page: Page) => page.evaluate(() => document.documentElement.dataset.loader)
const at = (page: Page, ms: number) => page.waitForFunction((t) => performance.now() >= t, ms, { polling: 'raf' })
const boxes = (page: Page) =>
  page.evaluate(() =>
    ['.count', '.crash'].map((name) => {
      const { x, y, width, height } = document.querySelector(name)!.getBoundingClientRect()
      return [x, y, width, height]
    }),
  )

async function started(page: Page): Promise<number> {
  await expect.poll(async () => (await seen(page)).playing, { timeout: 5000 }).toBeDefined()
  return (await seen(page)).playing!
}

test('a first visit plays for about two seconds and ends as the stage, with nothing left to settle', async ({ page }) => {
  await watch(page)
  await page.goto('/')
  const start = await started(page)
  await at(page, start + 2100)
  expect(await state(page)).toBe('done')
  const { done } = await seen(page)
  expect(done! - start).toBeGreaterThanOrEqual(1500)
  expect(done! - start).toBeLessThanOrEqual(2100)
  await expect(page.locator('.crash')).toBeEnabled()

  const then = await boxes(page)
  await page.waitForTimeout(1500)
  const later = await boxes(page)
  then.flat().forEach((value, i) => expect(Math.abs(value - later.flat()[i]!)).toBeLessThanOrEqual(1))
})

// Before it plays, some parts are drawn once, unseen, to make the graphics card ready. None of that may stay.
test('it leaves every part as the build wrote it', async ({ page }) => {
  const styles = () => page.locator('.stage, .server :is(.first, .second), .load').evaluateAll((all) => all.map((el) => (el.getAttribute('style') ?? '').replaceAll(' ', '').replace(/;$/, '')))
  await page.goto('/')
  await expect(page.locator('.crash')).toBeEnabled()
  const played = await styles()
  // The second visit has only a short fade.
  await page.reload()
  await expect(page.locator('.crash')).toBeEnabled()
  expect(await page.locator('html').getAttribute('data-entrance')).toBe('short')
  expect(played.length).toBeGreaterThan(3)
  expect(played).toEqual(await styles())
})

// The way from this test to the page takes its own time, so the page notes when the key came.
// The WebKit of these tests draws without a graphics card, and there up to 711 ms were measured.
test('a key at 300 ms ends it within 600 ms', async ({ page, browserName }) => {
  await watch(page)
  await page.goto('/')
  const start = await started(page)
  await at(page, start + 300)
  expect(await state(page)).toBe('playing')
  await page.keyboard.press('Escape')
  await expect.poll(() => state(page), { timeout: 2000 }).toBe('done')
  const { key, done } = await seen(page)
  expect(key! - start).toBeGreaterThanOrEqual(300)
  expect(done! - key!).toBeLessThan(browserName === 'webkit' ? 900 : 600)
})

// WebKit runs the script of the page also when the style sheet is still on its way. Every length of the scene comes from the styles.
test('a style sheet that comes late does not break the scene', async ({ page, run }) => {
  await page.route('**/*.css', async (route) => {
    await new Promise((done) => setTimeout(done, 1200))
    await route.continue()
  })
  await page.goto('/')
  await expect(page.locator('html[data-loader="done"]')).toBeAttached({ timeout: 10_000 })
  await expect(page.locator('.crash')).toBeEnabled()
  await page.locator('.crash').click()
  await expect(page.locator('.after')).toBeVisible({ timeout: 15_000 })
  await expect(page.locator('.count')).toHaveText(shown(run('three').samples.at(-1)![1]))
  expect(await page.locator('.world, .room').evaluateAll((all) => all.map((el) => el.getAttribute('style')).join())).not.toContain('NaN')
})

test('with a font that never arrives the button works at 4,000 ms', async ({ page }) => {
  await page.route('**/*.woff2', () => {
    // never answered
  })
  await watch(page)
  await page.goto('/', { waitUntil: 'commit' })
  // Counted from the moment at which the page is there: a busy computer can be slow to open it.
  await at(page, (await started(page)) + 4000)
  expect(await state(page)).not.toBe('playing')
  await page.locator('.crash').click({ timeout: 1000 })
  await expect(page.locator('.server[data-state="down"]').first()).toBeVisible({ timeout: 1000 })
})

// Moves the clock of the page by hand until the page has opened, and gives the time that this took. A slow browser would add
// its own frames to a short fade.
async function fade(page: Page): Promise<number> {
  for (let i = 0; i < 40 && (await state(page)) !== 'done'; i++) await page.clock.runFor(10)
  const { playing, done } = await seen(page)
  return done! - playing!
}

test('to load the page again takes at most 300 ms', async ({ page }) => {
  await page.clock.install({ time: 0 })
  await page.clock.pauseAt(1000)
  await watch(page)
  await page.goto('/')
  await page.clock.runFor(4000)
  expect(await state(page)).toBe('done')
  await page.reload()
  expect(await state(page)).toBe('playing')
  expect(await fade(page)).toBeLessThanOrEqual(300)
  await expect(page.locator('.crash')).toBeEnabled()
})

test('who comes from another page of the site, or goes back to the first one, has seen the entrance', async ({ page }) => {
  const entrance = () => page.locator('html').getAttribute('data-entrance')
  await page.goto('/evidence/')
  await page.locator('.name a').click()
  await expect(page.locator('.crash')).toBeEnabled()
  expect(await entrance()).toBe('short')
  await page.goto('/evidence/')
  await page.goBack()
  await expect(page.locator('.crash')).toBeEnabled()
  expect(await entrance()).toBe('short')
  // A visitor from somewhere else has not.
  await page.goto('/', { referer: 'https://other.example/', waitUntil: 'commit' })
  expect(await (await page.waitForFunction(() => document.documentElement.dataset.entrance)).jsonValue()).toBe('full')
})

test('with reduced motion it is a fade of 200 ms and nothing moves', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.clock.install({ time: 0 })
  await page.clock.pauseAt(1000)
  await watch(page)
  await page.goto('/')
  expect(await state(page)).toBe('playing')
  const moving = await page.evaluate(() =>
    document.getAnimations().filter((animation) =>
      (animation.effect as KeyframeEffect).getKeyframes().some((frame) => 'transform' in frame || 'translate' in frame || 'rotate' in frame || 'scale' in frame),
    ).length,
  )
  expect(moving).toBe(0)
  expect(await fade(page)).toBeLessThanOrEqual(250)
})

test('without scripts there is no loader and the stage is there', async ({ browser, baseURL }) => {
  const plain = await browser.newContext({ javaScriptEnabled: false, baseURL })
  const page = await plain.newPage()
  await page.goto('/')
  expect(await page.locator('html').getAttribute('data-loader')).toBeNull()
  for (const part of ['.stage h1', '.count', '.servers', '.label']) {
    await expect(page.locator(part)).toBeVisible()
    await expect(page.locator(part)).toHaveCSS('opacity', '1')
  }
  await plain.close()
})
