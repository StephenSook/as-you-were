// The second button of the first page: to the crash of a real server, and back.
import type { Page } from '@playwright/test'
import { expect, recorded, shown, test } from './serve.ts'

const screens = [[1920, 1080], [1440, 900], [1366, 768], [1280, 720], [1152, 720], [1100, 700], [1024, 768], [768, 1024], [700, 500], [641, 900], [414, 896], [390, 844], [375, 667], [360, 740], [320, 568]] as const

test('the second button leads to the crash of a real server, and there the same place leads back', async ({ page, run }) => {
  await page.goto('/')
  await expect(page.locator('html[data-loader="done"]')).toBeAttached({ timeout: 10_000 })
  const way = page.locator('.other a:visible')
  await expect(way).toHaveCount(1)
  // This is the made-up sample, and nothing of it was recorded.
  await expect(way).toHaveText('A crash of the real server')
  await way.click()
  await expect(page).toHaveURL(/\/\?run=real$/)
  await expect(page.locator('.stage[data-run="real"] .crash')).toBeEnabled()
  await expect(page.locator('h1')).toHaveText('A real server crashes, and its machine goes on.')
  await expect(way).toHaveCount(1)
  await expect(way).toHaveText('A crash of three virtual servers')
  expect(run('three').servers).toBe(3)
  await way.click()
  await expect(page.locator('.stage[data-run="three"] .crash')).toBeEnabled()
  // From the one virtual server the way leads to the real one too.
  await page.goto('/?run=one')
  await expect(page.locator('.stage[data-run="one"] .crash')).toBeEnabled()
  await expect(way).toHaveText('A crash of the real server')
})

test('without scripts the way leads to where the real server is shown without them', async ({ browser, baseURL }) => {
  const context = await browser.newContext({ baseURL, javaScriptEnabled: false })
  const page = await context.newPage()
  await page.goto('/')
  await page.locator('.other a:visible').click()
  await expect(page).toHaveURL(/\/evidence\/#real$/)
  await expect(page.locator('#real h2')).toBeInViewport()
  await context.close()
})

type Box = { name: string; left: number; right: number; top: number; bottom: number }

// The second button, and what stands around it. Of the words the letters themselves, not the room that a line has.
const around = (page: Page, first: string): Promise<{ way: Box; words: Box; others: Box[] }> => page.evaluate((first) => {
  const box = (name: string, el: Element | Range) => {
    const { left, right, top, bottom } = el.getBoundingClientRect()
    return { name, left, right, top, bottom }
  }
  const words = (name: string, el = document.querySelector(name)!) => {
    const range = document.createRange()
    range.selectNodeContents(el)
    return box(name, range)
  }
  const way = [...document.querySelectorAll('.other a')].find((a) => a.getClientRects().length > 0)!
  return { way: box('the second button', way), words: words('its words', way), others: [box(first, document.querySelector(first)!), words('.label'), box('.down', document.querySelector('.down')!)] }
}, first)

test.describe('on the recorded page', () => {
  test.use({ built: recorded })
  test.skip(!!process.env.BASE, 'BASE names one built page, and it is the other one')

  for (const path of ['/', '/?run=real'])
    test(`${path}: the second button stands beside the first one or in one line under it, clear of all else, before and after the crash`, async ({ page }) => {
      await page.goto(path)
      await expect(page.locator('html[data-loader="done"] .crash')).toBeEnabled({ timeout: 10_000 })
      await expect(page.locator('.other a:visible')).toHaveText(path === '/' ? 'A crash of the real server, recorded' : 'A crash of three virtual servers, recorded')
      for (const first of ['.crash', '.after']) {
        if (first === '.after') {
          await page.locator('.crash').click()
          await expect(page.locator('.after')).toBeVisible({ timeout: 20_000 })
        }
        for (const [width, height] of screens) {
          await page.setViewportSize({ width, height })
          const { way, words, others } = await around(page, first)
          const at = `${first} at ${width} x ${height}`
          const told = JSON.stringify({ way, words, others })
          expect.soft(way.left, `${at}: ${told}`).toBeGreaterThanOrEqual(8)
          expect.soft(way.right, `${at}: ${told}`).toBeLessThanOrEqual(width - 8)
          const [slab, label, down] = others as [Box, Box, Box]
          if (width >= 1100) {
            // Beside it, at the same height.
            expect.soft(way.left - slab.right, `beside ${at}: ${told}`).toBeGreaterThanOrEqual(12)
            expect.soft(Math.abs(way.top + way.bottom - slab.top - slab.bottom) / 2, `beside ${at}: ${told}`).toBeLessThanOrEqual(8)
            expect.soft([way.left - words.left, words.right - way.right, way.top - words.top, words.bottom - way.bottom].every((over) => over <= -3), `its words, ${at}: ${told}`).toBe(true)
          } else {
            expect.soft(words.top, `under ${at}: ${told}`).toBeGreaterThanOrEqual(slab.bottom - 1)
            expect.soft(words.bottom - words.top, `one line, ${at}: ${told}`).toBeLessThan(24)
          }
          for (const other of [label, down]) {
            const apart = words.left >= other.right || words.right <= other.left || words.top >= other.bottom - 1 || words.bottom <= other.top + 1
            expect.soft(apart, `${other.name} ${at}: ${told}`).toBe(true)
          }
          // A finger finds it.
          expect.soft(Math.min(way.right - way.left, way.bottom - way.top), at).toBeGreaterThanOrEqual(24)
        }
        await page.setViewportSize({ width: 1440, height: 900 })
      }
    })

  test('the run that the second button opens is the first one of its series, and its end has the count of that series', async ({ page, run }) => {
    await page.goto('/')
    await expect(page.locator('html[data-loader="done"] .crash')).toBeEnabled({ timeout: 10_000 })
    // No count stands on the button. The one that belongs to the run comes at its end.
    await expect(page.locator('.other')).not.toContainText(/\d/)
    await page.locator('.other .to-real').click()
    const data = run('real')
    await expect(page.locator('.label')).toContainText('1 real server on AMD')
    await page.locator('.stage[data-run="real"] .crash').click({ timeout: 10_000 })
    await expect(page.locator('.after')).toContainText(`It went on ${shown(data.went_on.value)} of ${shown(data.of.value)} times.`, { timeout: 20_000 })
  })
})
