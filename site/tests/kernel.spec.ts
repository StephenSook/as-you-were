// What the owner of a server asks first: whether it needs a kernel of ours. The words, where they stand, and what they lead to.
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import type { Page } from '@playwright/test'
import { kernelLimit, kernelShort, kernelsIn } from '../src/data/kernels.ts'
import { down, expect, recorded, still, test } from './serve.ts'

test.use({ built: recorded })
test.skip(!!process.env.BASE, 'BASE names one built page, and it is the other one')

const file = 'raise/state/src/kernels.rs'
const root = join(import.meta.dirname, '..', '..')
const kernels = kernelsIn(readFileSync(join(root, file), 'utf8'))
const short = 'No custom kernel: the server keeps its Ubuntu kernel.'
const words = `No custom kernel: the server keeps its Ubuntu kernel, and the second Linux starts from that same kernel file. ${kernelShort(kernels)}`

// The letters themselves, and not the room that a line has.
const boxes = (page: Page, names: string[]) => page.evaluate((all) => all.map((name) => {
  const range = document.createRange()
  range.selectNodeContents(document.querySelector(name)!)
  const { left, right, top, bottom } = range.getBoundingClientRect()
  return { name, left, right, top, bottom }
}), names)

for (const path of ['/', '/?run=three'])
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

test('the others have one line of it under the stage, over the one on the hundred crashes, and it leads to the limits', async ({ page, browserName }) => {
  test.slow()
  for (const [width, height] of [[1024, 768], [768, 1024], [414, 896], [390, 844], [390, 664], [360, 740], [320, 568]] as const) {
    await page.setViewportSize({ width, height })
    await page.goto('/')
    await expect(page.locator('html[data-loader="done"] .crash')).toBeEnabled({ timeout: 10_000 })
    await expect(page.locator('.act .kernel')).toBeHidden()
    const said = page.locator('.notes .kernel a')
    await expect(page.locator('.notes .kernel')).toHaveText(short)
    await expect(said).toHaveText(short)
    const at = `${width} x ${height}`
    await down(page)
    await still(page)
    // All of the link is in the window, and a finger that is put anywhere on its words touches it: nothing cuts it off or lies over it.
    const { box, missed } = await said.evaluate((link) => {
      const words = document.createRange()
      words.selectNodeContents(link)
      const [{ left, right, top, bottom }, line] = [link.getBoundingClientRect(), words.getBoundingClientRect()]
      const places = [0.02, 0.25, 0.5, 0.75, 0.98].flatMap((x) => [0.15, 0.5, 0.85].map((y) => [x, y] as const))
      return { box: { left, right, top, bottom }, missed: places.filter(([x, y]) => !link.contains(document.elementFromPoint(line.left + line.width * x, line.top + line.height * y))) }
    })
    expect.soft(Math.min(box.left, box.top, width - box.right, height - box.bottom), `in the window, ${at}: ${JSON.stringify(box)}`).toBeGreaterThanOrEqual(0)
    expect.soft(missed, `where a finger does not touch it, ${at}`).toEqual([])
    // The share that WebKit gives for something in space is wrong: it says 0.66 of a link that is painted whole.
    if (browserName !== 'webkit') await expect.soft(said, at).toBeInViewport({ ratio: 0.99, timeout: 10_000 })
    const [own, hundred] = await boxes(page, ['.notes .kernel a', '.notes .hundred a'])
    expect.soft(own!.bottom - own!.top, `one line, ${at}`).toBeLessThan(30)
    expect.soft(own!.left, at).toBeGreaterThanOrEqual(8)
    expect.soft(own!.right, at).toBeLessThanOrEqual(width - 8)
    expect.soft(own!.bottom, at).toBeLessThanOrEqual(hundred!.top + 1)
  }
  await still(page)
  await page.locator('.notes .kernel a').click()
  await expect(page).toHaveURL(/\/evidence\/#limits$/)
})

test('its link leads to the limits, and there the three things that a server needs stand beside each other', async ({ page }) => {
  await page.goto('/')
  await expect(page.locator('html[data-loader="done"] .crash')).toBeEnabled({ timeout: 10_000 })
  await page.locator('.act .kernel a').click()
  await expect(page).toHaveURL(/\/evidence\/#limits$/)
  // The heading is there whole, and not cut by the edge of the window.
  await expect.poll(() => page.locator('#limits').evaluate((h2) => h2.getBoundingClientRect().top)).toBeGreaterThanOrEqual(16)
  const needs = page.locator('#limits + .needs > div')
  await expect(needs.locator('dt')).toHaveText(['Kernel', 'Memory', 'Secure Boot and AVIC'])
  await expect(needs.locator('dd')).toHaveText([
    kernelLimit(kernels),
    'It is set aside at the start, which takes one restart.',
    "Both have to be off. virtax's installer switches AVIC on, and mine switches it off.",
  ])
  for (const need of await needs.all()) await expect(need).toBeInViewport({ ratio: 1 })
  const tops = await needs.evaluateAll((all) => all.map((one) => one.getBoundingClientRect().top))
  expect(new Set(tops).size).toBe(1)
  // The steps of the installation have that one restart, and the check before it refuses a server with Secure Boot.
  expect(readFileSync(join(root, 'docs', 'INSTALL.md'), 'utf8')).toContain('Restart the server when the installer says so.')
  expect(readFileSync(join(root, 'raise', 'install', 'preflight.sh'), 'utf8')).toMatch(/^right_boot\(\) \{ \[ "\$boot" = 0 \].*\nneed 'secure boot' /m)
  // virtax's installer writes the option that switches AVIC on, and ours has the one that is read after it.
  expect(readFileSync(join(root, 'virtax', 'installer', 'node', 'install-node.sh'), 'utf8')).toContain("$'options kvm_amd avic=1\\n'")
  expect(readFileSync(join(root, 'raise', 'install', 'install.sh'), 'utf8')).toMatch(/^\[ "\$keeps" != machines \] \|\| bash "\$here\/apic\.sh" off$/m)
  expect(readFileSync(join(root, 'raise', 'install', 'apic.sh'), 'utf8')).toContain('options kvm_amd avic=0')
  // Each build has the line that says so.
  const links = needs.first().locator('a')
  await expect(links).toHaveText(kernels.map(({ release }) => release))
  for (const [i, { line }] of kernels.entries()) await expect(links.nth(i)).toHaveAttribute('href', new RegExp(`/blob/[0-9a-f]{40}/${file}#L${line}$`))
})

test('without scripts it can be read on every screen, once', async ({ browser, baseURL }) => {
  const context = await browser.newContext({ baseURL, javaScriptEnabled: false })
  const page = await context.newPage()
  await page.goto('/')
  for (const width of [1440, 1100, 768, 390]) {
    await page.setViewportSize({ width, height: 844 })
    await expect(page.locator('.kernel:visible')).toHaveCount(1)
    await expect(page.locator('.kernel:visible')).toHaveText(short)
  }
  await context.close()
})
