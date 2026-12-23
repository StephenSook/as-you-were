// The tilt: one element, marked data-tilt, lies flat at the top of the page and tips back as the page scrolls.
// Two screens of scroll are enough to finish the move. Its angle is the one in tokens/tokens.json.
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import type { Page } from '@playwright/test'
import { expect, test } from './serve.ts'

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
  await page.waitForTimeout(900)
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

test('on a phone the angle is the smaller one', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/')
  await expect(page.locator('.crash')).toBeEnabled()
  expect(await tipped(page)).not.toBeNull()
  await scrollTo(page, 2)
  expect(Math.abs((await tipped(page))! - degrees('tilt-phone'))).toBeLessThanOrEqual(1)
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
  await expect(events).toHaveCount(run('sample').events.length)
  for (const event of await events.all()) {
    await event.scrollIntoViewIfNeeded()
    await expect(event).toBeVisible()
  }
  await context.close()
})
