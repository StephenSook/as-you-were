// The scroll bar, pulled by a mouse while the page drives to the road by itself. No event tells the page of that hand.
import { expect, test } from './serve.ts'

// Without a window the browser is told to hide its bars.
test.use({ launchOptions: { ignoreDefaultArgs: ['--hide-scrollbars'] } })

for (const [width, height] of [[1440, 900], [390, 844]] as const)
  test(`a hand on the scroll bar ends the drive of the page, at ${width} x ${height}`, async ({ page }) => {
    await page.setViewportSize({ width, height })
    await page.goto('/')
    await expect(page.locator('html[data-loader="done"] .crash')).toBeEnabled({ timeout: 10_000 })
    const { bar, high, long } = await page.evaluate(() => {
      const { clientWidth, scrollHeight } = document.documentElement
      return { bar: innerWidth - clientWidth, high: innerHeight, long: scrollHeight }
    })
    expect(bar, 'the bar is there').toBeGreaterThan(5)
    // The thumb is as much of the bar as the window is of the page, and at the top of the page it begins at its upper end.
    const thumb = (high * high) / long
    const x = width - bar / 2
    const y = thumb * 0.8
    await page.locator('.down').click()
    await expect.poll(() => page.evaluate(() => scrollY)).toBeGreaterThan(10)
    await page.mouse.move(x, y)
    await page.mouse.down()
    await page.mouse.move(x, y + high / 3, { steps: 4 })
    // The arrow drives only about half a window down, so this place is the hand's.
    await expect.poll(() => page.evaluate(() => scrollY)).toBeGreaterThan(high)
    const pulled = await page.evaluate(() => scrollY)
    // Longer than a whole drive.
    await page.waitForTimeout(1200)
    expect(Math.abs((await page.evaluate(() => scrollY)) - pulled), 'it stays where the hand holds it').toBeLessThan(3)
    await page.mouse.up()
    await page.waitForTimeout(600)
    expect(Math.abs((await page.evaluate(() => scrollY)) - pulled), 'and where the hand left it').toBeLessThan(3)
  })
