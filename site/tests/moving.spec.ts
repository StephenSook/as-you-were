// The moving picture of the real server on /evidence/: whose it is, that it can be stopped, and who does not get it.
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import type { Locator, Page } from '@playwright/test'
import { stillOf } from '../src/evidence/moving.ts'
import { expect, recorded, shown, test } from './serve.ts'

test.use({ built: recorded })
test.skip(!!process.env.BASE, 'BASE names one built page, and it is the other one')

const inRepo = (name: string): string => readFileSync(join(import.meta.dirname, '..', '..', 'docs', 'pictures', name), 'utf8')
const picture = (page: Page): Locator => page.locator('#real .moving img')
// Its size, and its place in its section: a click can scroll the page.
const place = (page: Page) => picture(page).evaluate((img) => {
  const [own, section] = [img.getBoundingClientRect(), img.closest('section')!.getBoundingClientRect()]
  return [own.top - section.top, own.left - section.left, own.width, own.height].map(Math.round)
})
const source = (page: Page): Promise<string> => picture(page).evaluate((img: HTMLImageElement) => img.currentSrc.split('/').at(-1)!)

async function open(page: Page): Promise<void> {
  await page.goto('/evidence/#real')
  await picture(page).evaluate((img: HTMLImageElement) => img.decode())
}

// Whether two looks at the picture differ. It repeats after 14 s, and rests for less than 3 s at its end.
async function moves(page: Page, looks: number): Promise<boolean> {
  const first = await picture(page).screenshot()
  for (let i = 1; i < looks; i++) {
    await page.waitForTimeout(500)
    if (!first.equals(await picture(page).screenshot())) return true
  }
  return false
}

test('it is the picture of the repository, it stands over the charts of its own rounds, and it says so in words', async ({ page, run }) => {
  const real = run('real')
  await open(page)
  for (const name of ['moving.svg', 'moving-narrow.svg']) {
    const answer = await page.request.get(`/pictures/${name}`)
    expect(answer.headers()['content-type']).toBe('image/svg+xml')
    expect(await answer.text()).toBe(inRepo(name))
    expect(await (await page.request.get(`/pictures/${name.replace('moving', 'still')}`)).text()).toBe(stillOf(inRepo(name)))
  }
  await expect(picture(page)).toHaveAttribute('alt', new RegExp(`answer ${shown(real.plain.samples.at(-1)![1])} is the last, .* comes ${shown(real.pause_ms)} ms after answer `))
  const below = await page.locator('#real .round').first().boundingBox()
  expect((await picture(page).boundingBox())!.y).toBeLessThan(below!.y)
  // Only the real server has one, and nothing on the page is wider than the screen for it.
  await expect(page.locator('.moving')).toHaveCount(1)
  for (const width of [1440, 1024, 641, 390, 320]) {
    await page.setViewportSize({ width, height: 900 })
    await expect.poll(() => source(page), { message: String(width) }).toBe(width > 640 ? 'moving.svg' : 'moving-narrow.svg')
    expect(await page.evaluate(() => document.documentElement.scrollWidth), String(width)).toBe(width)
  }
})

test('its button stops it where it stands, and plays it again', async ({ page }) => {
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 })
    await open(page)
    const button = page.locator('.moving button')
    await expect(button).toHaveText('Stop the picture')
    expect(await moves(page, 12), `it moves at ${width}`).toBe(true)
    const before = await place(page)
    await button.click()
    await expect(button).toHaveText('Play the picture')
    await picture(page).evaluate((img: HTMLImageElement) => img.decode())
    expect(await source(page)).toBe(width > 640 ? 'still.svg' : 'still-narrow.svg')
    expect(await moves(page, 4), `it stands at ${width}`).toBe(false)
    expect(await place(page)).toEqual(before)
    await button.click()
    await expect(button).toHaveText('Stop the picture')
    await picture(page).evaluate((img: HTMLImageElement) => img.decode())
    expect(await moves(page, 12), `it moves again at ${width}`).toBe(true)
  }
})

test('who asked for less movement gets the still one, and no button', async ({ page }) => {
  const asked: string[] = []
  page.on('request', (request) => asked.push(request.url()))
  await page.emulateMedia({ reducedMotion: 'reduce' })
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 })
    await open(page)
    expect(await source(page)).toBe(width > 640 ? 'still.svg' : 'still-narrow.svg')
    expect(await moves(page, 4)).toBe(false)
    await expect(page.locator('.moving button')).toBeHidden()
  }
  expect(asked.filter((url) => url.includes('/moving'))).toEqual([])
})

test('it has the light look of its page where the system is dark too', { tag: '@picture' }, async ({ page }) => {
  const looks: Buffer[] = []
  for (const colorScheme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme, reducedMotion: 'reduce' })
    await open(page)
    looks.push(await picture(page).screenshot())
  }
  expect(looks[0]!.equals(looks[1]!)).toBe(true)
  // The same file by itself does have both.
  expect(inRepo('moving.svg')).toContain('@media (prefers-color-scheme:dark)')
})

test('without scripts nothing could stop it, so only the charts are there', async ({ browser, baseURL }) => {
  const context = await browser.newContext({ baseURL, javaScriptEnabled: false })
  const page = await context.newPage()
  await page.goto('/evidence/#real')
  await expect(page.locator('.moving')).toBeHidden()
  await expect(page.locator('#real svg.chart').first()).toBeVisible()
  await context.close()
})

test('the round over it names its build, and the way leads to how the 100-round build did', async ({ page, run }) => {
  await page.goto('/evidence/')
  // The 100-round build did it in two series. The long one stands first in the table, and the way leads to that.
  const later = run('real-hundred')
  const [own, next] = [run('real'), later].map(({ version }) => version.split('+ayw.')[1]!)
  const said = page.locator('#real > p', { hasText: 'did it again' })
  await expect(said).toHaveText(`This was my build ${own}. My later build ${next} did it again in ${shown(later.went_on.value)} of ${shown(later.of.value)} crashes.`)
  await said.locator('a').click()
  const row = page.locator('tr:target')
  await expect(row).toHaveAttribute('data-tally', 'real-hundred')
  await expect(row).toBeInViewport({ ratio: 1 })
  await expect(page.locator('table.counts .build', { hasText: next })).toHaveText(`My build ${next}, of the 100 rounds`)
  await expect(page.locator('table.counts .build', { hasText: next })).toBeInViewport({ ratio: 1 })
})
