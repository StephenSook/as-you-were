// How the build that is handed in did on a real server: beside the headline of a wide screen, and in the first two lines under the stage of the others.
import type { Page } from '@playwright/test'
import type { Long } from '../src/data/run.ts'
import { down, expect, recorded, shown, still, test } from './serve.ts'

test.use({ built: recorded })
test.skip(!!process.env.BASE, 'BASE names one built page, and it is the other one')

const words = 'The build I hand in held 10 of 10 and 50 of 50 rounds, and 23 of 25 crashes'

// The letters of each line, and not the room that it has.
const boxes = (page: Page, names: string[]) => page.evaluate((all) => all.map((name) => {
  const words = document.createRange()
  words.selectNodeContents(document.querySelector(name)!)
  const { left, right, top, bottom } = words.getBoundingClientRect()
  return { name, left, right, top, bottom }
}), names)

for (const [path, id] of [['/', 'real-hundred'], ['/?run=three', 'three']] as const)
  test(`${path}: a wide screen has its count beside the headline, and it keeps clear of all else before and after the crash`, async ({ page, run }) => {
    const sizes = [[1920, 1080], [1440, 900], [1366, 768], [1280, 720], [1180, 820], [1152, 720], [1100, 900], [1100, 700]] as const
    // The recorded run plays at its own length, once at each size.
    const plays = 10_000 + run(id).events.at(-1)!.t_ms
    test.setTimeout(sizes.length * (plays + 5_000))
    for (const [width, height] of sizes) {
      await page.setViewportSize({ width, height })
      await page.goto(path)
      await expect(page.locator(`html[data-loader="done"] .stage[data-run="${id}"] .crash`)).toBeEnabled({ timeout: 10_000 })
      const own = page.locator('.also a')
      // Once is enough.
      await expect(page.locator('.hundred')).toBeHidden()
      await expect(own).toHaveText(words)
      for (const when of ['before', 'after']) {
        if (when === 'after') {
          await page.locator('.crash').click()
          await expect(page.locator('.after')).toBeVisible({ timeout: plays })
          await expect(page.locator('.count')).toHaveText(shown(run(id).samples.at(-1)![1]), { timeout: 15_000 })
        }
        const [way, ...others] = await boxes(page, ['.also a', '.stage h1', '.stage .count', '.stage .beam', '.stage .name', '.stage .about', '.stage .act'])
        const at = `${when} the crash at ${width} x ${height}`
        expect.soft(way!.left, at).toBeGreaterThanOrEqual(0)
        expect.soft(way!.right, at).toBeLessThanOrEqual(width - 8)
        for (const { name, ...other } of others) {
          const apart = way!.left >= other.right + 6 || way!.right <= other.left - 6 || way!.top >= other.bottom - 1 || way!.bottom <= other.top + 1
          expect.soft(apart, `${name} ${at}: ${JSON.stringify({ way, other })}`).toBe(true)
        }
        // Beside the large letters of the headline that is too little: there it has 24 px, or it lies as far under it.
        const title = others[0]!
        expect.soft(Math.max(way!.left - title.right, way!.top - title.bottom), `the headline ${at}: ${JSON.stringify({ way, title })}`).toBeGreaterThanOrEqual(24)
      }
    }
  })

test('a screen without that room has them in two lines, the first ones under the stage, and the run keeps its place', async ({ page, run }) => {
  test.slow()
  for (const path of ['/', '/?run=three'])
    for (const [width, height] of [[1024, 768], [768, 1024], [414, 896], [390, 844], [360, 740], [320, 568]] as const) {
      await page.setViewportSize({ width, height })
      await page.goto(path)
      await expect(page.locator('html.space[data-loader="done"] .crash')).toBeEnabled({ timeout: 10_000 })
      await expect(page.locator('.also')).toBeHidden()
      const said = page.locator('.hundred a')
      await expect(said).toHaveText(words)
      const at = `${path} at ${width} x ${height}`
      // The arrow leads to where it can be read, over the heading and under the servers.
      await down(page)
      await expect.poll(() => page.evaluate(() => scrollY), { message: at }).toBeGreaterThan(100)
      await still(page)
      const [line, notes, heading] = await boxes(page, ['.hundred a', '.notes', '.road h2'])
      const feet = await page.locator('.server .second .front').first().evaluate((el) => el.getBoundingClientRect().bottom)
      expect.soft(line!.left, at).toBeGreaterThanOrEqual(8)
      expect.soft(line!.right, at).toBeLessThanOrEqual(width - 8)
      expect.soft(notes!.top, `${at}, the servers`).toBeGreaterThan(feet)
      expect.soft(notes!.bottom, `${at}, the heading`).toBeLessThanOrEqual(heading!.top + 1)
      // With the words on the kernel about in the middle between the two, so that nobody takes them for a part of the heading.
      const share = ((notes!.top + notes!.bottom) / 2 - feet) / (heading!.top - feet)
      expect.soft(share, `${at}, the middle`).toBeGreaterThan(0.35)
      expect.soft(share, `${at}, the middle`).toBeLessThan(0.65)
      expect.soft(heading!.bottom, at).toBeLessThanOrEqual(height)
      const rows = await said.locator('span').evaluateAll((all) => all.map((one) => { const words = document.createRange(); words.selectNodeContents(one); return words.getBoundingClientRect() }))
      expect(rows).toHaveLength(2)
      for (const row of rows) expect.soft(row.bottom - row.top, `${at}, two lines`).toBeLessThan(30)
      expect.soft(rows[1]!.top, `${at}, two lines`).toBeGreaterThanOrEqual(rows[0]!.bottom - 3)
      expect.soft(Number(await page.locator('.notes').evaluate((el) => getComputedStyle(el).opacity)), at).toBe(1)
      // Its box holds all of the words, or a browser may draw a part of them only.
      const [whole, part] = await page.locator('.notes').evaluate((el) => {
        const words = document.createRange()
        words.selectNodeContents(el)
        return [el, words].map((one) => one.getBoundingClientRect())
      })
      expect.soft(whole!.left, `${at}, all of it`).toBeLessThanOrEqual(part!.left + 0.5)
      expect.soft(whole!.right, `${at}, all of it`).toBeGreaterThanOrEqual(part!.right - 0.5)
      // Without the notes every part of the run lies where it lies with it.
      const places = () => page.evaluate(() => [...document.querySelectorAll<HTMLElement>('.road h2, .step, .silence, .close')].map((el) => el.style.top))
      const before = await places()
      expect(before.length).toBeGreaterThan(5)
      await page.locator('.notes').evaluate((el) => el.remove())
      await page.setViewportSize({ width: width - 1, height })
      await page.setViewportSize({ width, height })
      await still(page)
      expect.soft(await places(), at).toEqual(before)
    }
})

test('a phone names the build that I hand in on its first screen, under the headline and clear of all else, and a wide screen does not say it twice', async ({ page, run }) => {
  test.setTimeout(150_000)
  for (const path of ['/', '/?run=three'])
    for (const [width, height] of [[768, 1024], [640, 900], [430, 932], [414, 896], [390, 844], [390, 660], [375, 667], [360, 740], [360, 640], [320, 568]] as const) {
      await page.setViewportSize({ width, height })
      await page.goto(path)
      await expect(page.locator('html[data-loader="done"] .crash')).toBeEnabled({ timeout: 10_000 })
      const said = page.locator('.handed a')
      const at = `${path} at ${width} x ${height}`
      await expect(said, at).toHaveText('My entry: 10 of 10 and 50 of 50 rounds, 23 of 25 crashes')
      await expect(said, at).toHaveAttribute('href', 'evidence/#handed-in')
      await expect(said, at).toBeInViewport({ ratio: 1 })
      for (const when of ['before', 'after']) {
        // The end of the run is there at once by its address.
        if (when === 'after') {
          await page.goto('about:blank')
          await page.goto(`${path}#at=999999999`)
          await expect(page.locator('.after')).toBeVisible({ timeout: 10_000 })
          await expect(page.locator('.count')).toHaveText(shown(run(path === '/' ? 'real-hundred' : 'three').samples.at(-1)![1]), { timeout: 15_000 })
        }
        const [line, title, count] = await boxes(page, ['.handed a', '.stage h1', '.stage .count'])
        const told = `${when} the crash, ${at}: ${JSON.stringify({ line, title, count })}`
        expect.soft(line!.left, told).toBeGreaterThanOrEqual(8)
        expect.soft(line!.right, told).toBeLessThanOrEqual(width - 8)
        expect.soft(line!.top, told).toBeGreaterThanOrEqual(title!.bottom - 4)
        const number = await page.locator('.count').evaluate((el) => el.getBoundingClientRect().top)
        expect.soft(number, `the number ${told}`).toBeGreaterThanOrEqual(line!.bottom - 2)
      }
      // A finger finds it.
      expect.soft(await said.evaluate((el) => el.parentElement!.getBoundingClientRect().height), at).toBeGreaterThanOrEqual(24)
    }
  for (const [width, height] of [[1440, 900], [1100, 700]] as const) {
    await page.setViewportSize({ width, height })
    await page.goto('/')
    await expect(page.locator('.also')).toBeVisible()
    await expect(page.locator('.handed')).toBeHidden()
  }
})

test('the first page and the proof lead to the page of the crashes that come live, and the way over the bars can be pressed on every screen', async ({ page }) => {
  for (const [width, height] of [[1440, 900], [1280, 720], [1100, 700], [1024, 768], [768, 1024], [641, 900], [414, 896], [390, 844], [360, 740], [320, 568]] as const) {
    await page.setViewportSize({ width, height })
    await page.goto('/')
    await expect(page.locator('html[data-loader="done"] .crash')).toBeEnabled({ timeout: 10_000 })
    const at = `${width} x ${height}`
    const way = page.locator('.tape .replay a')
    await expect(way, at).toHaveText('live machine')
    // The slider lies over the bars and their words. This way lies over the slider.
    expect.soft(await way.evaluate((el) => {
      const { left, top, width, height } = el.getBoundingClientRect()
      return [0.1, 0.5, 0.9].every((x) => [0.2, 0.5, 0.8].every((y) => document.elementFromPoint(left + width * x, top + height * y) === el))
    }), at).toBe(true)
    // A finger finds it.
    expect.soft((await way.boundingBox())!.height, at).toBeGreaterThanOrEqual(24)
  }
  for (const [path, part] of [['/', '.tape .replay a'], ['/evidence/', 'nav a[href="../live/"]'], ['/evidence/', '#handed-in a[href="../live/"]']] as const) {
    await page.goto(path)
    const link = page.locator(part)
    await expect(link, `${path} ${part}`).toHaveCount(1)
    expect(new URL((await link.getAttribute('href'))!, page.url()).pathname).toBe('/live/')
  }
  await page.goto('/')
  await expect(page.locator('html[data-loader="done"] .crash')).toBeEnabled({ timeout: 10_000 })
  await page.locator('.tape .replay a').click()
  await expect(page).toHaveURL(/\/live\/$/)
  await expect(page.locator('h1')).toHaveText(/^I crash(ed)? a real server every two hours/)
})

test('both ways lead to its part of the proof, which is the first one there, and the hundred crashes of an earlier build come after it', async ({ page, run }) => {
  await page.goto('/')
  await expect(page.locator('html[data-loader="done"] .crash')).toBeEnabled({ timeout: 10_000 })
  await expect(page.locator('.hundred a')).toHaveAttribute('href', 'evidence/#handed-in')
  await page.locator('.also a').click()
  await expect(page).toHaveURL(/\/evidence\/#handed-in$/)
  await expect(page.locator('#handed-in h2')).toBeInViewport()
  // Each count stands there with a link to its rounds.
  await expect(page.locator('#handed-in a')).toHaveText(['10 of 10', '23 of 25', '50 of 50', '14.7 s', '3.7 s', '50 of 50', 'The live page'])
  await expect(page.locator('#handed-in a').first()).toHaveAttribute('href', /\/blob\/[0-9a-f]{40}\/results\/rented-11\/counted\.txt#L\d+$/)
  await expect(page.locator('#handed-in a').nth(1)).toHaveAttribute('href', /\/blob\/[0-9a-f]{40}\/results\/rented-12\/README\.md$/)
  for (const i of [2, 3, 4, 5]) await expect(page.locator('#handed-in a').nth(i)).toHaveAttribute('href', /\/blob\/[0-9a-f]{40}\/results\/rented-13\/counted\.txt#L\d+$/)
  const long = run('real-hundred') as unknown as Long
  const { value, kept, path, line } = long.went_on
  const count = page.locator('#handed-in + #real-hundred > p').first().locator('a').first()
  await expect(count).toHaveText(`${shown(value)} of ${shown(long.of.value)}`)
  await expect(count).toHaveAttribute('href', new RegExp(`/blob/${kept}/${path}#L${line}$`))
})
