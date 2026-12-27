import { expect, type Page } from '@playwright/test'

// The words of the panic lie on the side of the fallen server. Its upper part is lit by the memory, and there they cannot be read.
// Under them are its lamps.
export async function panicStays(page: Page, paths: readonly string[], screens: readonly (readonly [number, number])[]): Promise<void> {
  await page.clock.install({ time: 0 })
  for (const path of paths)
    for (const [width, height] of screens) {
      await page.setViewportSize({ width, height })
      await page.clock.resume()
      await page.goto(path)
      await page.clock.runFor(5000)
      // Else it goes on while the test looks, and on a slow computer the panic is over by then.
      await page.clock.pauseAt((await page.evaluate(() => Date.now())) + 1000)
      await page.locator('.crash').click()
      await page.clock.runFor(900)
      const place = await page.locator('.panic').first().evaluate((el) => {
        const face = (el as HTMLElement).offsetParent as HTMLElement
        const long = new DOMMatrixReadOnly(getComputedStyle(el).transform).d
        const top = (el as HTMLElement).offsetTop
        return { top: top / face.offsetHeight, bottom: (top + (el as HTMLElement).offsetHeight * long) / face.offsetHeight, lines: el.textContent!.length }
      })
      expect(place.lines).toBeGreaterThan(10)
      expect.soft(place.top, `${path} at ${width}: top`).toBeGreaterThan(0.2)
      expect.soft(place.bottom, `${path} at ${width}: bottom`).toBeLessThan(0.97)
    }
}
