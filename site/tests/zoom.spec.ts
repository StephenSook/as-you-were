// A reader who zooms in has a smaller screen all of a sudden. Then the page has to be the one that such a screen gets when it is opened.
import type { Page } from '@playwright/test'
import { expect, recorded, still, test } from './serve.ts'

test.use({ built: recorded })
test.skip(!!process.env.BASE, 'BASE names one built page, and it is the other one')

const tall = { width: 1440, height: 900 }
// The same window at 200 percent.
const zoomed = { width: 720, height: 450 }

const open = async (page: Page, size: typeof tall): Promise<void> => {
  await page.setViewportSize(size)
  await page.goto('/')
  await expect(page.locator('html[data-loader="done"] .crash')).toBeEnabled({ timeout: 10_000 })
}
const play = async (page: Page): Promise<void> => {
  await page.locator('.crash').click()
  await expect(page.locator('.stage[data-played]')).toBeAttached({ timeout: 20_000 })
  // Then the page lifts once by itself.
  await page.waitForTimeout(2500)
}

// Where everything lies on the page that has a place of its own, and how it stands in space.
const places = (page: Page) =>
  page.evaluate(() => {
    scrollTo(0, 0)
    const all = document.querySelectorAll('.stage, .stage > *, .count, .server, .server > .bar, .after a, .road, .road h2, .rail a, .step, .step h3, .silence, .events > li, .events a, .close > *')
    return [...all].map((el) => {
      const { left, top, width, height } = el.getBoundingClientRect()
      return `${el.tagName} ${el.className} ${[left, top, width, height].map(Math.round).join(' ')} ${getComputedStyle(el).opacity}`
    }).concat(`the page ${document.documentElement.scrollHeight}`)
  })

test('zoomed in to 200 percent the page scrolls to the result and to the proof, as one that was opened so', async ({ page }) => {
  await open(page, tall)
  await play(page)
  await page.setViewportSize(zoomed)
  const result = page.locator('.after')
  await result.evaluate((el) => el.scrollIntoView({ block: 'center' }))
  await expect(result).toBeInViewport({ ratio: 1 })
  await page.evaluate(() => scrollTo(0, 0))
  await page.evaluate(() => (document.activeElement as HTMLElement).blur())
  for (let i = 0; i < 5 && !(await page.evaluate(() => document.activeElement!.matches('.after a'))); i++) await page.keyboard.press('Tab')
  await expect(result.locator('a')).toBeFocused()
  await expect(result.locator('a')).toBeInViewport({ ratio: 1 })
})

const drive = async (page: Page): Promise<void> => {
  await page.evaluate(() => scrollTo(0, 2 * innerHeight))
  await still(page)
}
// A phone, and the same one held on its side.
const phone = { width: 390, height: 844 }
const turned = { width: 844, height: 390 }

for (const [what, before, high, low] of [
  ['at its top', async () => {}, tall, zoomed],
  ['played', play, tall, zoomed],
  ['on the road', drive, tall, zoomed],
  ['on the road of a phone', drive, phone, turned],
] as const)
  test(`${what}: made low and then tall again the page is each time the one that such a screen gets`, async ({ page, context }) => {
    test.slow()
    const other = await context.newPage()
    await open(page, high)
    await before(page)
    for (const size of [low, high]) {
      await open(other, size)
      if (what === 'played') await play(other)
      await page.bringToFront()
      await page.setViewportSize(size)
      await page.evaluate(() => scrollTo(0, 0))
      await page.waitForTimeout(1500)
      const wanted = await places(other)
      expect(wanted.length).toBeGreaterThan(50)
      expect(await places(page), `${size.width} x ${size.height}`).toEqual(wanted)
    }
  })

test('zoomed in on the road the reader stays at the same step, and the focus on the same link', async ({ page }) => {
  await open(page, tall)
  await page.evaluate(() => document.querySelectorAll<HTMLElement>('.rail a')[2]!.click())
  await page.waitForTimeout(1000)
  await still(page)
  const step = page.locator('.road .step').nth(2)
  await expect(step).toHaveAttribute('data-now', '')
  await step.locator('.events a').first().focus()
  await still(page)
  await page.setViewportSize(zoomed)
  await expect(step.locator('h3')).toBeInViewport()
  await expect(step.locator('.events a').first()).toBeFocused()
  await page.setViewportSize(tall)
  await still(page)
  await expect(step).toHaveAttribute('data-now', '')
  await expect(step.locator('h3')).toBeInViewport()
  await expect(step.locator('.events a').first()).toBeFocused()
})
