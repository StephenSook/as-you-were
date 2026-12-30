// The second button of the first page, on the pages of the recorded runs: its words, its place, and the run that it opens.
import type { Page } from '@playwright/test'
import { expect, recorded, shown, test } from './serve.ts'

test.use({ built: recorded })
test.skip(!!process.env.BASE, 'BASE names one built page, and it is the other one')

const screens = [[1920, 1080], [1440, 900], [1366, 768], [1280, 720], [1152, 720], [1100, 700], [1024, 768], [768, 1024], [700, 500], [641, 900], [414, 896], [390, 844], [375, 667], [360, 740], [320, 568]] as const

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

for (const path of ['/', '/?run=three'])
  test(`${path}: the second button stands beside the first one or in one line under it, clear of all else, before and after the crash`, async ({ page }) => {
    await page.goto(path)
    await expect(page.locator('html[data-loader="done"] .crash')).toBeEnabled({ timeout: 10_000 })
    await expect(page.locator('.other a:visible')).toHaveText(path === '/' ? 'A crash of three virtual servers, recorded' : 'A crash of the real server, recorded')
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

test('the page opens with a round of the hundred, the second button leads to three virtual servers and back, and the end of each has the count of its series', async ({ page, run }) => {
  await page.goto('/')
  await expect(page.locator('html[data-loader="done"] .crash')).toBeEnabled({ timeout: 10_000 })
  // No count stands on the button. The one that belongs to the run comes at its end.
  await expect(page.locator('.other')).not.toContainText(/\d/)
  const [first, three] = [run('real-hundred'), run('three')]
  await expect(page.locator('.label')).toContainText('1 real server on AMD')
  await page.locator('.stage[data-run="real-hundred"] .crash').click()
  // It is the count of an earlier build, and says so. The corner has the counts of the one that is handed in.
  const count = `${shown(first.went_on.value)} of ${shown(first.of.value)}`
  await expect(page.locator('.after')).toContainText(`An earlier build: ${count} went on. virtax v0.1.19 alone: 0 of ${first.plain.of.value}.`, { timeout: 20_000 })
  await expect(page.locator('.also')).toContainText('The build I hand in held 10 of 10 and 50 of 50 rounds, and 23 of 25 crashes')
  await page.locator('.other a:visible').click()
  await expect(page).toHaveURL(/\/\?run=three$/)
  await expect(page.locator('.label')).toContainText('3 virtual servers on AMD')
  await page.locator('.stage[data-run="three"] .crash').click({ timeout: 10_000 })
  await expect(page.locator('.after')).toContainText(`${shown(three.went_on.value)} of ${shown(three.of.value)} machines went on, in ${shown(three.rounds.value)} runs.`, { timeout: 20_000 })
  await page.locator('.other a:visible').click()
  await expect(page).toHaveURL(/\/$/)
  await expect(page.locator('.stage[data-run="real-hundred"] .crash')).toBeEnabled({ timeout: 10_000 })
})

test('without scripts the second button leads to where the three virtual servers are shown without them', async ({ browser, baseURL }) => {
  const context = await browser.newContext({ baseURL, javaScriptEnabled: false })
  const page = await context.newPage()
  await page.goto('/')
  await expect(page.locator('h1')).toHaveText('A real server crashes, and its machines go on.')
  await page.locator('.other a:visible').click()
  await expect(page).toHaveURL(/\/evidence\/#three$/)
  await expect(page.locator('#three h2')).toBeInViewport()
  await context.close()
})
