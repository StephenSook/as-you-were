// Every page has a way to the front of the repository, in sight when it opens.
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { expect, recorded, test } from './serve.ts'

test.use({ built: recorded })
test.skip(!!process.env.BASE, 'BASE names one built page, and it is the other one')

const { repository } = JSON.parse(readFileSync(join(import.meta.dirname, '..', 'package.json'), 'utf8')) as { repository: string }

for (const path of ['/', '/?run=three', '/how/', '/evidence/', '/count/', '/no-such-page'])
  test(`${path}: the link "Code" leads to the repository, in the first window of each screen`, async ({ page }) => {
    await page.goto(path)
    if (path.startsWith('/') && !/how|evidence|count|no-such/.test(path)) await expect(page.locator('html[data-loader="done"] .crash')).toBeEnabled({ timeout: 10_000 })
    const link = page.getByRole('link', { name: 'Code', exact: true })
    await expect(link).toHaveCount(1)
    await expect(link).toHaveAttribute('href', repository)
    for (const [width, height] of [[1920, 1080], [1440, 900], [1100, 700], [1024, 768], [768, 1024], [414, 896], [390, 844], [375, 667], [360, 740], [320, 568]] as const) {
      await page.setViewportSize({ width, height })
      const at = `${path} at ${width} x ${height}`
      const box = (await link.boundingBox())!
      expect.soft(box.x, at).toBeGreaterThanOrEqual(8)
      expect.soft(box.x + box.width, at).toBeLessThanOrEqual(width - 8 + (width < 641 ? 8 : 0))
      expect.soft(box.y + box.height, at).toBeLessThanOrEqual(height)
      // A finger finds it, and nothing lies over it.
      expect.soft(Math.min(box.width, box.height), at).toBeGreaterThanOrEqual(24)
      expect.soft(await link.evaluate((el) => {
        const { left, right, top, bottom } = el.getBoundingClientRect()
        return el.contains(document.elementFromPoint((left + right) / 2, (top + bottom) / 2))
      }), at).toBe(true)
    }
    await link.focus()
    await page.keyboard.press('Shift+Tab')
    await page.keyboard.press('Tab')
    await expect(link).toBeFocused()
    expect(await link.evaluate((el) => parseFloat(getComputedStyle(el).outlineWidth))).toBeGreaterThanOrEqual(2)
  })
