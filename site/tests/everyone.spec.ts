// What the page gives to someone who does not see it.
import type { Page } from '@playwright/test'
import { aroundPause, expect, openAt, rest, shown, still, test } from './serve.ts'

test('a screen reader gets the count before and after the crash once, and not the running number', async ({ page, browser, baseURL, run }) => {
  const { before, after } = aroundPause(run('three'))
  const sentence = `Last count before the silence: ${shown(before)}. First count after: ${shown(after)}.`
  const plain = await browser.newContext({ javaScriptEnabled: false, baseURL })
  for (const view of [page, await plain.newPage()]) {
    await view.goto('/')
    await expect(view.locator('.count')).toHaveAttribute('aria-hidden', 'true')
    const heard = await view.locator('.stage').ariaSnapshot()
    expect(heard).toContain(sentence)
    expect(heard.split(sentence).length - 1).toBe(1)
    // The big number itself is not in what is read out.
    expect(heard).not.toContain((await view.locator('.count').textContent())!.trim() + '\n')
  }
  await plain.close()
})

// The lowest of the wide screens and the smallest phone: there the lanes have the least room.
const screens = [[1280, 720], [360, 740]] as const

// Where the focus is: its name, whether it shows, and whether the reader can see the thing itself.
const focused = (page: Page) =>
  page.evaluate(() => {
    const el = document.activeElement as HTMLElement
    if (el === document.body) return null
    const box = el.getBoundingClientRect()
    const [x, y] = [box.left + box.width / 2, box.top + box.height / 2]
    const over = document.elementFromPoint(x, y)
    const ring = getComputedStyle(el)
    return {
      name: el.getAttribute('href') ?? el.className,
      ring: ring.outlineStyle !== 'none' && parseFloat(ring.outlineWidth) >= 2,
      seen: box.left >= 0 && box.right <= innerWidth && box.top >= 0 && box.bottom <= innerHeight && !!over && (el.contains(over) || over.contains(el)),
    }
  })

for (const [width, height] of screens)
  test(`at ${width} x ${height} everything can be reached and used with the keyboard alone`, async ({ page, run }) => {
    test.slow()
    const events = run('three').events.length
    const steps = new Set(run('three').events.map((e) => e.step)).size
    await page.setViewportSize({ width, height })
    await openAt(page, '/')
    const stops: string[] = []
    for (let i = 0; i < 60; i++) {
      await page.keyboard.press('Tab')
      await rest(page)
      const at = await focused(page)
      if (!at) break
      expect.soft(at, `stop ${i + 1}`).toMatchObject({ ring: true, seen: true })
      stops.push(at.name)
      // The button plays the run, and the arrow leads down to the road. Until then the road is not there for the focus.
      if (at.name === 'crash' || at.name === '#run') await page.keyboard.press('Enter')
      if (at.name === 'crash') {
        await page.clock.runFor(8000)
        await expect(page.locator('.after')).toBeVisible()
      }
      if (at.name === '#run') await rest(page)
    }
    // Only the ways to how it works and to the code stand before the button.
    expect(stops.slice(0, 2)).toEqual(width >= 1100 ? ['how/', 'https://github.com/StephenSook/as-you-were'] : ['https://github.com/StephenSook/as-you-were', 'crash'])
    expect(stops.indexOf('crash')).toBeLessThan(3)
    expect(stops.filter((name) => name.includes('/blob/'))).toHaveLength(events)
    expect(stops.filter((name) => name.startsWith('#at-'))).toHaveLength(steps)
    expect(stops).toContain('evidence/')
    expect(stops).toContain('count/')
  })

test('a press on a link of the road does not drive the page away under the pointer', async ({ page }) => {
  await page.goto('/')
  await expect(page.locator('html[data-loader="done"]')).toBeAttached({ timeout: 10_000 })
  await page.evaluate(() => window.scrollTo(0, 1.35 * innerHeight))
  await still(page)
  const pressed = await page.evaluate(() => {
    ;(window as { clicked?: string }).clicked = ''
    document.addEventListener('click', (click) => {
      click.preventDefault()
      ;(window as { clicked?: string }).clicked = (click.target as Element).closest('a')?.href ?? 'no link'
    })
    const seen = [...document.querySelectorAll<HTMLAnchorElement>('.road .events a')].map((link) => ({ link, box: link.getBoundingClientRect() }))
      .find(({ link, box }) => box.top > innerHeight / 2 && box.bottom < innerHeight && link.contains(document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2)))
    return seen && { href: seen.link.href, x: seen.box.left + seen.box.width / 2, y: seen.box.top + seen.box.height / 2, place: scrollY }
  })
  expect(pressed, 'a link must be in sight').toBeTruthy()
  // A hand holds the button for about a tenth of a second.
  await page.mouse.move(pressed!.x, pressed!.y)
  await page.mouse.down()
  await page.waitForTimeout(120)
  await page.mouse.up()
  expect(await page.evaluate(() => [(window as { clicked?: string }).clicked, scrollY])).toEqual([pressed!.href, pressed!.place])
})

for (const [how, options] of [
  ['with motion', {}],
  ['with reduced motion', { reducedMotion: 'reduce' }],
  ['without scripts', { javaScriptEnabled: false }],
] as const)
  test(`${how} no page can be pushed sideways, at any width`, async ({ browser, baseURL }) => {
    const context = await browser.newContext({ baseURL, ...options })
    const page = await context.newPage()
    for (const path of ['/', '/?run=one', '/?run=real', '/how/', '/evidence/', '/count/']) {
      await page.goto(path)
      for (const width of [1920, 1280, 768, 390, 360]) {
        await page.setViewportSize({ width, height: 800 })
        const pushed = await page.evaluate(() => {
          window.scrollTo(500, window.scrollY)
          return window.scrollX
        })
        expect.soft(pushed, `${path} at ${width} px`).toBe(0)
      }
    }
    await context.close()
  })
