// The way from the first page to the crash of a real server, and back.
import { expect, shown, test } from './serve.ts'

const screens = [[1920, 1080], [1440, 900], [1280, 720], [1100, 700], [1024, 768], [768, 1024], [700, 500], [641, 900], [414, 896], [390, 844], [375, 667], [360, 740], [320, 568]] as const

test('the first screen says that it also happened on a real server, how often, and leads there', async ({ page, run }) => {
  const { went_on, of, longest, plain } = run('real')
  await page.goto('/')
  await expect(page.locator('html[data-loader="done"]')).toBeAttached({ timeout: 10_000 })
  const way = page.locator('.also a:not(.to-kubernetes):visible')
  await expect(way).toHaveCount(1)
  // What a visitor sees first: both counts, and how long the caller waited at most.
  await expect(way).toHaveText(
    `Real server: ${shown(went_on.value)} of ${shown(of.value)} times, silent for ${longest!.text} at most. ` +
      `Plain virtax ${plain.version.replace('vx ', 'v')}: ${shown(plain.went_on.value)} of ${shown(plain.of.value)}`,
  )
  for (const one of await way.locator('.against .where').all()) await expect(one).toBeInViewport({ ratio: 1 })
  await way.click()
  await expect(page).toHaveURL(/\/\?run=real$/)
  await expect(page.locator('.stage[data-run="real"] .crash')).toBeEnabled()
  await expect(page.locator('h1')).toHaveText('A real server crashes, and its machine goes on.')
  // There the same place leads back.
  const three = run('three')
  await expect(way).toHaveCount(1)
  await expect(way).toHaveText(`All three servers: ${shown(three.went_on.value)} of ${shown(three.of.value)} machines`)
  await way.click()
  await expect(page.locator('.stage[data-run="three"] .crash')).toBeEnabled()
  // From the one virtual server the way leads to the real one too.
  await page.goto('/?run=one')
  await expect(page.locator('.stage[data-run="one"] .crash')).toBeEnabled()
  await expect(way).toHaveText(/^Real server: /)
})

test('without scripts the way leads to where the real server is shown without them', async ({ browser, baseURL }) => {
  const context = await browser.newContext({ baseURL, javaScriptEnabled: false })
  const page = await context.newPage()
  await page.goto('/')
  await page.locator('.also a:not(.to-kubernetes):visible').click()
  await expect(page).toHaveURL(/\/evidence\/#real$/)
  await expect(page.locator('#real h2')).toBeInViewport()
  await context.close()
})

for (const path of ['/', '/?run=real'])
  test(`${path}: the way keeps clear of the name, of the headline, of the count and of the edge on every screen`, async ({ page }) => {
    await page.goto(path)
    await expect(page.locator('html[data-loader="done"] .crash')).toBeEnabled({ timeout: 10_000 })
    for (const [width, height] of screens) {
      await page.setViewportSize({ width, height })
      const { way, others } = await page.evaluate(() => {
        // The letters themselves, not the room that a line has.
        const box = (el: Element) => {
          const words = document.createRange()
          words.selectNodeContents(el)
          const { left, right, top, bottom } = words.getBoundingClientRect()
          return { left, right, top, bottom }
        }
        return {
          way: box([...document.querySelectorAll('.also a')].find((a) => a.getClientRects().length > 0)!),
          others: ['.stage .name', '.stage h1', '.stage .count'].map((name) => ({ name, ...box(document.querySelector(name)!) })),
        }
      })
      const at = `${width} x ${height}`
      expect.soft(way.left, at).toBeGreaterThanOrEqual(0)
      expect.soft(way.right, at).toBeLessThanOrEqual(width - 8)
      for (const { name, ...other } of others) {
        const apart = way.left >= other.right + 6 || way.right <= other.left - 6 || way.top >= other.bottom - 1 || way.bottom <= other.top + 1
        expect.soft(apart, `${name} at ${at}: ${JSON.stringify({ way, other })}`).toBe(true)
      }
    }
  })
