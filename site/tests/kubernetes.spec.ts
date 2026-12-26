// What a small Kubernetes saw: beside the headline of a wide screen, in the first two lines under the stage of the others, and on /evidence/.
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
    const watched = run('kubernetes') as unknown as Watched
    const sizes = [[1920, 1080], [1440, 900], [1366, 768], [1280, 720], [1180, 820], [1152, 720], [1100, 900], [1100, 700]] as const
    // The recorded run plays at its own length, once at each size.
    const plays = 10_000 + run(id).events.at(-1)!.t_ms
    test.setTimeout(sizes.length * (plays + 5_000))
    for (const [width, height] of sizes) {
      await page.setViewportSize({ width, height })
      await page.goto(path)
      await expect(page.locator(`html[data-loader="done"] .stage[data-run="${id}"] .crash`)).toBeEnabled({ timeout: 10_000 })
      const own = page.locator('.also .to-kubernetes')
      // Once is enough.
      await expect(page.locator('.watched')).toBeHidden()
      await expect(own).toHaveText(`Kubernetes on virtual servers: no change of a node or a pod in ${often(watched)}. Plain virtax: ${often(watched.plain)}`)
      for (const when of ['before', 'after']) {
        if (when === 'after') {
          await page.locator('.crash').click()
          await expect(page.locator('.after')).toBeVisible({ timeout: plays })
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
        // Beside the large letters of the headline that is too little: there each of the two has 24 px, or it lies as far under it.
        const [beside, title] = [others[0]!, others[1]!]
        for (const note of [way!, beside])
          expect.soft(Math.max(note.left - title.right, note.top - title.bottom), `the headline ${at}: ${JSON.stringify({ note, title })}`).toBeGreaterThanOrEqual(24)
      }
    }
  })

test('a screen without that room has them in two lines, the first ones under the stage, and the run keeps its place', async ({ page, run }) => {
  test.slow()
  const watched = run('kubernetes') as unknown as Watched
  for (const path of ['/', '/?run=real'])
    for (const [width, height] of [[1024, 768], [768, 1024], [414, 896], [390, 844], [360, 740], [320, 568]] as const) {
      await page.setViewportSize({ width, height })
      await page.goto(path)
      await expect(page.locator('html.space[data-loader="done"] .crash')).toBeEnabled({ timeout: 10_000 })
      await expect(page.locator('.also .to-kubernetes')).toBeHidden()
      const said = page.locator('.watched a')
      await expect(said).toHaveText(`Kubernetes on virtual servers: no change of a node or a pod in ${often(watched)}. Plain virtax: ${often(watched.plain)}`)
      const at = `${path} at ${width} x ${height}`
      // The arrow leads to where it can be read, over the heading and under the servers.
      await page.locator('.down').click()
      await expect.poll(() => page.evaluate(() => scrollY), { message: at }).toBeGreaterThan(100)
      await still(page)
      const [line, heading] = await boxes(page, ['.watched a', '.road h2'])
      const feet = await page.locator('.server .second .front').first().evaluate((el) => el.getBoundingClientRect().bottom)
      expect.soft(line!.left, at).toBeGreaterThanOrEqual(8)
      expect.soft(line!.right, at).toBeLessThanOrEqual(width - 8)
      expect.soft(line!.top, `${at}, the servers`).toBeGreaterThan(feet)
      expect.soft(line!.bottom, `${at}, the heading`).toBeLessThanOrEqual(heading!.top + 1)
      // About in the middle between the two, so that nobody takes it for a part of the heading.
      const share = ((line!.top + line!.bottom) / 2 - feet) / (heading!.top - feet)
      expect.soft(share, `${at}, the middle`).toBeGreaterThan(0.35)
      expect.soft(share, `${at}, the middle`).toBeLessThan(0.65)
      expect.soft(heading!.bottom, at).toBeLessThanOrEqual(height)
      const rows = await said.locator('span').evaluateAll((all) => all.map((one) => { const words = document.createRange(); words.selectNodeContents(one); return words.getBoundingClientRect() }))
      expect(rows).toHaveLength(2)
      for (const row of rows) expect.soft(row.bottom - row.top, `${at}, two lines`).toBeLessThan(30)
      expect.soft(rows[1]!.top, `${at}, two lines`).toBeGreaterThanOrEqual(rows[0]!.bottom - 3)
      expect.soft(Number(await page.locator('.watched').evaluate((el) => getComputedStyle(el).opacity)), at).toBe(1)
      // Its box holds all of the words, or a browser may draw a part of them only.
      const [whole, part] = await page.locator('.watched').evaluate((el) => {
        const words = document.createRange()
        words.selectNodeContents(el)
        return [el, words].map((one) => one.getBoundingClientRect())
      })
      expect.soft(whole!.left, `${at}, all of it`).toBeLessThanOrEqual(part!.left + 0.5)
      expect.soft(whole!.right, `${at}, all of it`).toBeGreaterThanOrEqual(part!.right - 0.5)
      // Without that line every part of the run lies where it lies with it.
      const places = () => page.evaluate(() => [...document.querySelectorAll<HTMLElement>('.road h2, .step, .silence, .close')].map((el) => el.style.top))
      const before = await places()
      expect(before.length).toBeGreaterThan(5)
      await page.locator('.watched').evaluate((el) => el.remove())
      await page.setViewportSize({ width: width - 1, height })
      await page.setViewportSize({ width, height })
      await still(page)
      expect.soft(await places(), at).toEqual(before)
    }
})

test('both ways lead to its proof: the counts with their lines, and the picture of the repository', async ({ page, run }) => {
  const watched = run('kubernetes') as unknown as Watched
  await page.goto('/')
  await expect(page.locator('html[data-loader="done"] .crash')).toBeEnabled({ timeout: 10_000 })
  await expect(page.locator('.watched a')).toHaveAttribute('href', 'evidence/#kubernetes')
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
