// What the owner of a server asks first: whether it needs a kernel of ours. The words, where they stand, and what they lead to.
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import type { Page } from '@playwright/test'
import { kernelsIn } from '../src/data/kernels.ts'
import { expect, recorded, test } from './serve.ts'

test.use({ built: recorded })
test.skip(!!process.env.BASE, 'BASE names one built page, and it is the other one')

const file = 'raise/state/src/kernels.rs'
const kernels = kernelsIn(readFileSync(join(import.meta.dirname, '..', '..', file), 'utf8'))
const words = /^No custom kernel: the server keeps its Ubuntu kernel, and the second Linux starts from that same kernel file\. So far \S+ kernel builds? (is|are) accepted\.$/

// The letters themselves, and not the room that a line has.
const boxes = (page: Page, names: string[]) => page.evaluate((all) => all.map((name) => {
  const range = document.createRange()
  range.selectNodeContents(document.querySelector(name)!)
  const { left, right, top, bottom } = range.getBoundingClientRect()
  return { name, left, right, top, bottom }
}), names)

for (const path of ['/', '/?run=real'])
  test(`${path}: a wide screen says it beside the button, clear of all else, until the button is pressed`, async ({ page }) => {
    await page.goto(path)
    await expect(page.locator('html[data-loader="done"] .crash')).toBeEnabled({ timeout: 10_000 })
    const said = page.locator('.act .kernel')
    await expect(said).toHaveText(words)
    for (const [width, height] of [[1920, 1080], [1440, 900], [1366, 625], [1280, 720], [1280, 600], [1152, 720], [1100, 700]] as const) {
      await page.setViewportSize({ width, height })
      await expect(said).toBeVisible()
      // Once is enough.
      await expect(page.locator('.notes')).toBeHidden()
      const at = `${path} at ${width} x ${height}`
      const [own, ...others] = await boxes(page, ['.act .kernel', '.intro', '.label'])
      const button = (await page.locator('.crash').boundingBox())!
      const feet = await page.locator('.server .second .front').evaluateAll((all) => Math.max(...all.map((el) => el.getBoundingClientRect().bottom)))
      expect.soft(own!.top, `the servers, ${at}`).toBeGreaterThanOrEqual(feet)
      expect.soft(own!.left, at).toBeGreaterThanOrEqual(8)
      expect.soft(button.x - own!.right, `the button, ${at}`).toBeGreaterThanOrEqual(16)
      // On the height of the button, with one line more than it at the most.
      expect.soft(Math.abs((own!.top + own!.bottom) / 2 - button.y - button.height / 2), at).toBeLessThanOrEqual(8)
      expect.soft(own!.bottom - own!.top, at).toBeLessThanOrEqual(76)
      for (const other of others) {
        const apart = own!.left >= other.right || own!.right <= other.left || own!.top >= other.bottom - 1 || own!.bottom <= other.top + 1
        expect.soft(apart, `${other.name}, ${at}: ${JSON.stringify({ own, other })}`).toBe(true)
      }
    }
    await page.locator('.crash').click()
    await expect(said).toBeHidden()
    await expect(page.locator('.after')).toBeVisible({ timeout: 20_000 })
    await expect(said).toBeHidden()
  })

test('the others have it under the stage, over the line on Kubernetes, and every line of it lies inside the screen', async ({ page }) => {
  test.slow()
  for (const [width, height] of [[1024, 768], [768, 1024], [414, 896], [390, 844], [390, 664], [360, 740], [320, 568]] as const) {
    await page.setViewportSize({ width, height })
    await page.goto('/')
    await expect(page.locator('html[data-loader="done"] .crash')).toBeEnabled({ timeout: 10_000 })
    await expect(page.locator('.act .kernel')).toBeHidden()
    const said = page.locator('.notes .kernel')
    await expect(said).toHaveText(words)
    const at = `${width} x ${height}`
    await page.locator('.down').click()
    for (const part of await said.locator('span, a').all()) await expect.soft(part, at).toBeInViewport({ ratio: 0.99, timeout: 10_000 })
    const [own, kubernetes] = await boxes(page, ['.notes .kernel', '.notes .watched'])
    expect.soft(own!.bottom, at).toBeLessThanOrEqual(kubernetes!.top + 1)
  }
})

test('its link leads to the limits, and there each build that is accepted has the line that says so', async ({ page }) => {
  await page.goto('/')
  await expect(page.locator('html[data-loader="done"] .crash')).toBeEnabled({ timeout: 10_000 })
  await page.locator('.act .kernel a').click()
  await expect(page).toHaveURL(/\/evidence\/#limits$/)
  const links = page.locator('.kernels a')
  await expect(links).toHaveText(kernels.map(({ release }) => release))
  await expect(links.first()).toBeInViewport()
  for (const [i, { line }] of kernels.entries()) await expect(links.nth(i)).toHaveAttribute('href', new RegExp(`/blob/[0-9a-f]{40}/${file}#L${line}$`))
})

test('without scripts it can be read on every screen, once', async ({ browser, baseURL }) => {
  const context = await browser.newContext({ baseURL, javaScriptEnabled: false })
  const page = await context.newPage()
  await page.goto('/')
  for (const width of [1440, 1100, 768, 390]) {
    await page.setViewportSize({ width, height: 844 })
    await expect(page.locator('.kernel:visible')).toHaveCount(1)
    await expect(page.locator('.kernel:visible')).toHaveText(words)
  }
  await context.close()
})
