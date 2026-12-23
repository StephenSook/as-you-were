// The entrance of the page. The page itself says when it plays: <html data-loader="playing">, then "done".
// A script sets both, so a page without scripts never has them.
import type { Page } from '@playwright/test'
import { expect, test } from './serve.ts'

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
  await expect.poll(async () => (await seen(page)).playing, { timeout: 1000 }).toBeDefined()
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

// The way from this test to the page takes its own time, so the page notes when the key came.
test('a key at 300 ms ends it within 600 ms', async ({ page }) => {
  await watch(page)
  await page.goto('/')
  const start = await started(page)
  await at(page, start + 300)
  expect(await state(page)).toBe('playing')
  await page.keyboard.press('Escape')
  await expect.poll(() => state(page), { timeout: 2000 }).toBe('done')
  const { key, done } = await seen(page)
  expect(key! - start).toBeGreaterThanOrEqual(300)
  expect(done! - key!).toBeLessThan(600)
})

test('with a font that never arrives the button works at 4,000 ms', async ({ page }) => {
  await page.route('**/*.woff2', () => {
    // never answered
  })
  await watch(page)
  await page.goto('/', { waitUntil: 'commit' })
  await at(page, 4000)
  expect(await state(page)).not.toBe('playing')
  await page.locator('.crash').click({ timeout: 1000 })
  await expect(page.locator('.server[data-state="down"]').first()).toBeVisible({ timeout: 1000 })
})

test('a second visit in the same session takes at most 300 ms', async ({ page }) => {
  await watch(page)
  await page.goto('/')
  await expect.poll(() => state(page), { timeout: 5000 }).toBe('done')
  await page.reload()
  await at(page, 400)
  expect(await state(page)).not.toBe('playing')
  const again = await seen(page)
  expect((again.done ?? 0) - (again.playing ?? 0)).toBeLessThanOrEqual(300)
  await expect(page.locator('.crash')).toBeEnabled()
})

test('with reduced motion it is a fade of 200 ms and nothing moves', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  // The clock of the page is moved by hand: a slow browser would add its own frames to the 200 ms.
  await page.clock.install({ time: 0 })
  await page.clock.pauseAt(1)
  await watch(page)
  await page.goto('/')
  for (let i = 0; i < 200 && (await state(page)) !== 'playing'; i++) await page.clock.runFor(10)
  const start = (await seen(page)).playing!
  const moving = await page.evaluate(() =>
    document.getAnimations().filter((animation) =>
      (animation.effect as KeyframeEffect).getKeyframes().some((frame) => 'transform' in frame || 'translate' in frame || 'rotate' in frame || 'scale' in frame),
    ).length,
  )
  expect(moving).toBe(0)
  for (let i = 0; i < 40 && (await state(page)) !== 'done'; i++) await page.clock.runFor(10)
  expect((await seen(page)).done! - start).toBeLessThanOrEqual(250)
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
