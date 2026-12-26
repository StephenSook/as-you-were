// What a small Kubernetes saw: beside the headline of a wide screen, at the end of the road of the others, and on /evidence/.
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import type { Page } from '@playwright/test'
import type { Watched } from '../src/data/run.ts'
import { expect, recorded, shown, still, test } from './serve.ts'

test.use({ built: recorded })
test.skip(!!process.env.BASE, 'BASE names one built page, and it is the other one')

const often = ({ unchanged, of }: Pick<Watched, 'unchanged' | 'of'>): string => `${shown(unchanged.value)} of ${shown(of.value)}`

// The letters of each line, and not the room that it has.
const boxes = (page: Page, names: string[]) => page.evaluate((all) => all.map((name) => {
  const words = document.createRange()
  words.selectNodeContents(document.querySelector(name)!)
  const { left, right, top, bottom } = words.getBoundingClientRect()
  return { name, left, right, top, bottom }
}), names)

for (const [path, id] of [['/', 'three'], ['/?run=real', 'real']] as const)
  test(`${path}: a wide screen has both counts beside the headline, and they keep clear of all else before and after the crash`, async ({ page, run }) => {
    test.slow()
    const watched = run('kubernetes') as unknown as Watched
    for (const [width, height] of [[1920, 1080], [1440, 900], [1366, 768], [1280, 720], [1152, 720], [1100, 700]] as const) {
      await page.setViewportSize({ width, height })
      await page.goto(path)
      await expect(page.locator(`html[data-loader="done"] .stage[data-run="${id}"] .crash`)).toBeEnabled({ timeout: 10_000 })
      const own = page.locator('.also .to-kubernetes')
      await expect(own).toHaveText(`Kubernetes in virtual servers saw no change in ${often(watched)} crashes. Plain virtax v0.1.19: ${often(watched.plain)}`)
      for (const when of ['before', 'after']) {
        if (when === 'after') {
          await page.locator('.crash').click()
          await expect(page.locator('.after')).toBeVisible({ timeout: 15_000 })
          await expect(page.locator('.count')).toHaveText(shown(run(id).samples.at(-1)![1]), { timeout: 15_000 })
        }
        const [way, ...others] = await boxes(page, ['.also .to-kubernetes', `.also .${id === 'real' ? 'to-first' : 'to-real'}`, '.stage h1', '.stage .count', '.stage .beam', '.stage .name', '.stage .act'])
        const at = `${when} the crash at ${width} x ${height}`
        expect.soft(way!.left, at).toBeGreaterThanOrEqual(0)
        expect.soft(way!.right, at).toBeLessThanOrEqual(width - 8)
        for (const { name, ...other } of others) {
          const apart = way!.left >= other.right + 6 || way!.right <= other.left - 6 || way!.top >= other.bottom - 1 || way!.bottom <= other.top + 1
          expect.soft(apart, `${name} ${at}: ${JSON.stringify({ way, other })}`).toBe(true)
        }
      }
    }
  })

test('a screen without that room has them at the end of the road, once and whole, and the first screen stays as it was', async ({ page, run }) => {
  test.slow()
  const watched = run('kubernetes') as unknown as Watched
  for (const path of ['/', '/?run=real'])
    for (const [width, height] of [[1024, 768], [768, 1024], [390, 844], [360, 740], [320, 568]] as const) {
      await page.setViewportSize({ width, height })
      await page.goto(path)
      await expect(page.locator('html[data-loader="done"] .crash')).toBeEnabled({ timeout: 10_000 })
      await expect(page.locator('.also .to-kubernetes')).toBeHidden()
      await page.evaluate(() => scrollTo(0, document.documentElement.scrollHeight))
      await still(page)
      const said = page.locator('.close .watched')
      await expect(said).toHaveText(`On virtual servers a small Kubernetes saw no change in ${often(watched)} crashes, with virtax alone in ${often(watched.plain)}.`)
      const feet = await page.locator('.server > .bar').first().evaluate((el) => el.getBoundingClientRect().bottom)
      for (const part of await page.locator(':is(.close > *, .close a):visible').all()) {
        const box = (await part.boundingBox())!
        const at = `${path} at ${width} x ${height}: ${await part.textContent()}`
        expect.soft(box.x, at).toBeGreaterThanOrEqual(0)
        expect.soft(box.x + box.width, at).toBeLessThanOrEqual(width)
        expect.soft(box.y, at).toBeGreaterThan(feet)
        expect.soft(box.y + box.height, at).toBeLessThanOrEqual(height)
      }
    }
})

test('both ways lead to its proof: the counts with their lines, and the picture of the repository', async ({ page, run }) => {
  const watched = run('kubernetes') as unknown as Watched
  await page.goto('/')
  await expect(page.locator('html[data-loader="done"] .crash')).toBeEnabled({ timeout: 10_000 })
  await expect(page.locator('.close .watched a')).toHaveAttribute('href', 'evidence/#kubernetes')
  await page.locator('.also .to-kubernetes').click()
  await expect(page).toHaveURL(/\/evidence\/#kubernetes$/)
  await expect(page.locator('#kubernetes h2')).toBeInViewport()
  const counts = [watched.unchanged, watched.went_on, watched.plain.unchanged, watched.plain.went_on]
  const links = page.locator('#kubernetes > p:not(.small) a')
  await expect(links).toHaveText(counts.map((one) => `${shown(one.value)} of ${shown(watched.of.value)}`))
  for (const [i, { kept, path, line }] of counts.entries()) await expect(links.nth(i)).toHaveAttribute('href', new RegExp(`/blob/${kept}/${path}#L${line}$`))
  const picture = page.locator('#kubernetes img')
  for (const [width, name] of [[1440, 'kubernetes.svg'], [390, 'kubernetes-narrow.svg'], [320, 'kubernetes-narrow.svg']] as const) {
    await page.setViewportSize({ width, height: 844 })
    await picture.scrollIntoViewIfNeeded()
    await picture.evaluate((img: HTMLImageElement) => img.decode())
    expect(await picture.evaluate((img: HTMLImageElement) => img.currentSrc.split('/').at(-1))).toBe(name)
    expect(await page.evaluate(() => document.documentElement.scrollWidth), String(width)).toBe(width)
    expect(await (await page.request.get(`/pictures/${name}`)).text()).toBe(readFileSync(join(import.meta.dirname, '..', '..', 'docs', 'pictures', name), 'utf8'))
  }
})
