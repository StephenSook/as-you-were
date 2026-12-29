// The slider that moves the run, the links that open the replay at a moment, and the line that says what this is.
import type { Page } from '@playwright/test'
import { aroundPause, differs, expect, openAt, rest, shown, test } from './serve.ts'

const slider = (page: Page) => page.locator('.tape input')
const here = (page: Page) => page.locator('.moment .here')

// Where a moment lies on the bars, as a place of the screen.
async function placeOf(page: Page, t: number): Promise<{ x: number; y: number }> {
  return slider(page).evaluate((el: HTMLInputElement, t) => {
    const lane = document.querySelector('.lane')!.getBoundingClientRect()
    const box = el.getBoundingClientRect()
    return { x: lane.left + (lane.width * (t - Number(el.min))) / (Number(el.max) - Number(el.min)), y: box.top + box.height / 2 }
  }, t)
}

for (const [width, height] of [[1440, 900], [390, 844]] as const)
  test(`at ${width} x ${height} a hand on the slider moves the run, and the page says what holds there on both sides`, async ({ page, run }) => {
    const data = run('three')
    const [from, to] = data.silences.find(([a, b]) => b - a === data.pause_ms)!
    const { before, after } = aroundPause(data)
    await page.setViewportSize({ width, height })
    await openAt(page, '/')
    await expect(slider(page)).toBeEnabled()
    // From before the crash into the silence, without a press of the button.
    const start = await placeOf(page, Number(await slider(page).inputValue()))
    const middle = await placeOf(page, (from + to) / 2)
    await page.mouse.move(start.x, start.y)
    await page.mouse.down()
    await page.mouse.move((start.x + middle.x) / 2, start.y, { steps: 4 })
    await page.mouse.move(middle.x, middle.y, { steps: 4 })
    await page.clock.runFor(2000)
    await expect(here(page)).toHaveText(new RegExp(`^No answer for [\\d,]+ of ${shown(data.pause_ms)} ms$`))
    await expect(page.locator('.count')).toHaveText(shown(before))
    await expect(page.locator('.server[data-state="down"]').first()).toBeVisible()
    await expect(page.locator('.crash')).toBeHidden()
    await expect(page.locator('.after')).toBeHidden()
    // The thumb is where the hand is.
    const t = Number(await slider(page).inputValue())
    expect(Math.abs((await placeOf(page, t)).x - middle.x)).toBeLessThan(2)
    // Two links, each to the line of the raw file with the last answer of its side.
    const links = await page.locator('.label a').evaluateAll((all) => all.map((a) => a.getAttribute('href')))
    expect(links).toHaveLength(2)
    expect(links[0]).toContain(`/blob/${data.kept}/${data.folder}/${data.answers}#L${data.sample_lines[data.samples.findLastIndex(([at]) => at <= t)]}`)
    expect(links[1]).toContain(`/blob/${data.plain.kept}/${data.plain.folder}/${data.plain.answers}#L`)
    // Let go: the address leads to this moment now.
    await page.mouse.up()
    await expect.poll(() => new URL(page.url()).hash).toBe(`#at=${t}`)

    // On to the answer that ends it, and back to before the crash: there the server stands again.
    const next = await placeOf(page, to + 20)
    await page.mouse.move(middle.x, middle.y)
    await page.mouse.down()
    await page.mouse.move(next.x + 2, next.y, { steps: 3 })
    await page.clock.runFor(2000)
    await expect(here(page)).toHaveText(new RegExp(`^(Answer ${shown(after)}|No answer for|Answer)`))
    expect(Number((await page.locator('.count').innerText()).replaceAll(',', ''))).toBeGreaterThanOrEqual(after)
    const early = await placeOf(page, from - 500)
    await page.mouse.move(early.x, early.y, { steps: 6 })
    await page.clock.runFor(2000)
    await expect(page.locator('.server[data-state="running"]')).toHaveCount(data.servers)
    // At the end of the slider the run has ended, and the result stands there.
    const end = await placeOf(page, data.samples.at(-1)![0])
    await page.mouse.move(end.x + 6, end.y, { steps: 3 })
    await page.mouse.up()
    await expect(page.locator('.after')).toBeVisible()
    await expect(page.locator('.moment')).toBeHidden()
  })

test('a link opens the replay in the silence, at the answer after it and at any time, and from there it plays on in real time', async ({ page, run }) => {
  const data = run('three')
  const [from, to] = data.silences.find(([a, b]) => b - a === data.pause_ms)!
  const { before, after } = aroundPause(data)
  const middle = Math.round((from + to) / 2)
  for (const [hash, said, count] of [
    ['#silence', `No answer for ${shown(middle - from)} of ${shown(data.pause_ms)} ms`, before],
    ['#answer', `Answer ${shown(after)}`, after],
    [`#at=${from + 7}`, `No answer for 7 of ${shown(data.pause_ms)} ms`, before],
  ] as const) {
    await openAt(page, `/${hash}`, '.tape input')
    await expect(here(page), hash).toHaveText(said)
    await expect(page.locator('.count'), hash).toHaveText(shown(count))
    // The first screen, and not the road.
    expect(await page.evaluate(() => scrollY), hash).toBe(0)
    await page.goto('about:blank')
  }
  // A link in the same page, as when somebody changes the address.
  await openAt(page, '/')
  await page.evaluate(() => (location.hash = '#silence'))
  await expect(here(page)).toHaveText(`No answer for ${shown(middle - from)} of ${shown(data.pause_ms)} ms`)
  await page.locator('.moment button').click()
  await expect(page.locator('.crash')).toHaveText(`Waiting for answer ${shown(after)}`)
  await page.clock.runFor(to - middle - 60)
  await expect(page.locator('.count')).toHaveText(shown(before))
  await page.clock.runFor(120)
  await expect(page.locator('.crash')).toHaveText(`Answer ${shown(after)} after ${shown(data.pause_ms)} ms`)
  await page.clock.runFor(data.samples.at(-1)![0] - to + 2000)
  await expect(page.locator('.after')).toBeVisible()
  // A link that names no moment changes nothing.
  await page.goto('about:blank')
  await openAt(page, '/#at=soon')
  await expect(page.locator('.crash')).toBeVisible()
  await expect(page.locator('.moment')).toBeHidden()
})

test('the keys move the slider, and it says where it is', async ({ page, run }) => {
  const data = run('three')
  const { before } = aroundPause(data)
  await openAt(page, '/')
  await slider(page).focus()
  const start = Number(await slider(page).inputValue())
  for (const key of ['ArrowRight', 'ArrowRight', 'ArrowRight', 'ArrowLeft']) await page.keyboard.press(key)
  await expect(slider(page)).toHaveValue(String(start + 200))
  await expect(page.locator('.moment')).toBeVisible()
  await expect(slider(page)).toHaveAttribute('aria-valuetext', await here(page).innerText())
  await expect.poll(() => new URL(page.url()).hash).toBe(`#at=${start + 200}`)
  await page.keyboard.press('Home')
  await expect(here(page)).toHaveText(/^Answer \d/)
  await page.keyboard.press('End')
  await expect(page.locator('.after')).toBeVisible()
  expect(before).toBeGreaterThan(0)
})

test('the ring of the focus goes around the bars and through none of their words', { tag: '@picture' }, async ({ page }) => {
  for (const [width, height] of [[1440, 900], [390, 844]] as const) {
    await page.setViewportSize({ width, height })
    await openAt(page, '/')
    const words = page.locator('.tape .replay, .tape .sides span')
    await expect(words).toHaveCount(3)
    const pictures = async (): Promise<Buffer[]> => Promise.all((await words.evaluateAll((all) => all.map((el) => {
      const range = document.createRange()
      range.selectNodeContents(el)
      const { x, y, width, height } = range.getBoundingClientRect()
      return { x, y, width, height }
    }))).map((clip) => page.screenshot({ clip })))
    const around = async (): Promise<Buffer> => {
      const { x, y, width, height } = (await page.locator('.tape').boundingBox())!
      return page.screenshot({ clip: { x: x - 7, y: y - 7, width: width + 14, height: height + 14 } })
    }
    const [bare, slab] = [await pictures(), await around()]
    for (let i = 0; i < 12 && !(await slider(page).evaluate((el) => el === document.activeElement)); i++) await page.keyboard.press('Tab')
    await expect(slider(page)).toBeFocused()
    const ringed = await pictures()
    for (const [i, picture] of ringed.entries()) expect(await differs(page, picture, bare[i]!), `word ${i + 1} at ${width}`).toBe(0)
    // The control: a ring is there.
    expect(await differs(page, await around(), slab), `the ring at ${width}`).toBeGreaterThan(1000)
    await page.goto('about:blank')
  }
})

test('while the run plays the bars fill, and virtax alone gets no answer after its crash', async ({ page, run }) => {
  const data = run('three')
  await openAt(page, '/')
  // How much of each bar can be seen, as a share of its width.
  const seen = () => page.locator('.lane').evaluateAll((all) => all.map((lane) => {
    const box = lane.getBoundingClientRect()
    const cut = parseFloat(getComputedStyle(lane.closest('.tape')!).getPropertyValue('--t')) / 100
    const bar = lane.querySelector('path')!.getBoundingClientRect()
    return Math.min(cut, (bar.right - box.left) / box.width)
  }))
  const early = await seen()
  expect(Math.abs(early[0]! - early[1]!)).toBeLessThan(0.05)
  await page.locator('.crash').click()
  await page.clock.runFor(data.samples.at(-1)![0])
  await expect(page.locator('.after')).toBeVisible()
  const late = await seen()
  expect(late[0]!).toBeGreaterThan(0.98)
  expect(late[1]!).toBeLessThan(0.3)
})

const screens = [[1920, 1080], [1440, 900], [1280, 720], [1100, 700], [1024, 768], [932, 430], [844, 390], [768, 1024], [641, 900], [414, 896], [390, 844], [375, 667], [360, 740], [320, 568]] as const

// A test for each of the two, so that neither needs as long as a slow browser has for both.
for (const path of ['/', '/?run=real'])
  test(`${path}: the bars keep clear of the servers and of all words, on every screen, before, in and after the run`, async ({ page }) => {
    test.slow()
    for (const [width, height] of screens) {
      await page.setViewportSize({ width, height })
      await openAt(page, path)
      const look = async (when: string): Promise<void> => {
        const at = `${path} at ${width} x ${height}, ${when}`
        const { tape, inside, others, page: wide } = await page.evaluate(() => {
          const box = (el: Element) => {
            const { left, right, top, bottom } = el.getBoundingClientRect()
            return { left, right, top, bottom }
          }
          const words = (el: Element) => {
            const range = document.createRange()
            range.selectNodeContents(el)
            return box(range as unknown as Element)
          }
          const seen = (el: Element | null): el is Element => !!el && el.getClientRects().length > 0
          const tape = document.querySelector('.tape')!
          return {
            page: innerWidth,
            tape: box(tape),
            inside: [...tape.querySelectorAll('.replay, .key span, .sides span, .lane')].filter(seen).map((el) => ({ what: el.className || el.textContent, ...(el.matches('.lane') ? box(el) : words(el)) })),
            others: [
              ...['.intro', '.label', '.other a', '.kernel'].map((what) => [what, document.querySelector(`.stage ${what}`)] as const).filter(([, el]) => seen(el)).map(([what, el]) => ({ what, ...words(el!) })),
              ...['.crash', '.after', '.moment', '.down'].map((what) => [what, document.querySelector(`.stage ${what}`)] as const).filter(([, el]) => seen(el)).map(([what, el]) => ({ what, ...box(el!) })),
              ...[...document.querySelectorAll('.first .top, .panic')].filter(seen).map((el) => ({ what: el.className, ...box(el) })),
            ],
          }
        })
        expect.soft(tape.left, at).toBeGreaterThanOrEqual(8)
        expect.soft(tape.right, at).toBeLessThanOrEqual(wide - 8)
        for (const part of inside) expect.soft(part.left >= tape.left + 4 && part.right <= tape.right - 4 && part.top >= tape.top && part.bottom <= tape.bottom + 0.5, `${part.what} in the slab, ${at}: ${JSON.stringify({ part, tape })}`).toBe(true)
        for (const other of others) {
          if (other.what !== '.down') expect.soft(other.left >= 4 && other.right <= wide - 4, `${other.what} in the screen, ${at}: ${JSON.stringify(other)}`).toBe(true)
          const apart = other.bottom <= tape.top + 1 || other.top >= tape.bottom - 1 || other.right <= tape.left || other.left >= tape.right
          expect.soft(apart, `${other.what}, ${at}: ${JSON.stringify({ other, tape })}`).toBe(true)
        }
      }
      await look('before')
      await page.locator('.crash').click()
      await page.clock.runFor(1500)
      await look('in the silence')
      await page.evaluate(() => (location.hash = '#silence'))
      await page.clock.runFor(2000)
      await expect(page.locator('.moment')).toBeVisible()
      await look('stopped by hand')
      await page.evaluate(() => (location.hash = '#at=999999'))
      await expect(page.locator('.after')).toBeVisible()
      await look('after')
    }
  })

test('that it is a replay can be read on the stage and beside all steps of the road', async ({ page, browser, baseURL }) => {
  const said = 'A replay of a made-up sample, not a run.'
  const inSight = (view: Page) => view.locator('.replay').evaluateAll((all) => all.filter((el) => {
    const { left, right, top, bottom } = el.getBoundingClientRect()
    const over = document.elementFromPoint((left + right) / 2, (top + bottom) / 2)
    return top >= 0 && bottom <= innerHeight && getComputedStyle(el).visibility === 'visible' && !!over && (over === el || el.contains(over) || over.contains(el) || !!el.closest('.tape')?.contains(over))
  }).map((el) => el.textContent))
  for (const [width, height] of [[1440, 900], [390, 844]] as const) {
    await page.setViewportSize({ width, height })
    await openAt(page, '/')
    expect(await inSight(page)).toEqual([said])
    for (const share of [0.3, 0.6, 1]) {
      await page.evaluate((share) => window.scrollTo(0, share * (document.documentElement.scrollHeight - innerHeight)), share)
      await rest(page)
      expect(await inSight(page), `${share} of the way at ${width}`).toContain(said)
    }
  }
  // The page that lies flat: without motion, and without scripts.
  for (const options of [{ reducedMotion: 'reduce' }, { javaScriptEnabled: false }] as const) {
    const context = await browser.newContext({ baseURL, ...options })
    const flat = await context.newPage()
    await flat.goto('/')
    if ('reducedMotion' in options) await expect(flat.locator('.crash')).toBeEnabled({ timeout: 10_000 })
    expect(await inSight(flat)).toEqual([said])
    for (const share of [0.3, 0.6, 1]) {
      await flat.evaluate((share) => window.scrollTo(0, share * (document.documentElement.scrollHeight - innerHeight)), share)
      expect(await inSight(flat), `${JSON.stringify(options)}, ${share} of the way`).toContain(said)
    }
    await context.close()
  }
})

// With such a name in the page Firefox sometimes left the replay again when the letters came. It then stood on the road, or had no servers.
test('with scripts no part of the page has the name of a moment, from the first one on', async ({ page }) => {
  await page.addInitScript(() => addEventListener('DOMContentLoaded', () => (document.documentElement.dataset.named = String(document.querySelectorAll('#silence, #answer').length))))
  for (const path of ['/', '/?run=real'])
    for (const hash of ['#silence', '#answer']) {
      await page.goto('about:blank')
      await page.goto(`${path}${hash}`)
      await expect(slider(page)).toBeEnabled({ timeout: 10_000 })
      await expect(page.locator('html'), `${path}${hash}`).toHaveAttribute('data-named', '0')
      await expect(page.locator('#silence, #answer'), `${path}${hash}`).toHaveCount(0)
      expect(await page.evaluate(() => scrollY), `${path}${hash}`).toBe(0)
    }
})

test('without scripts the bars are a picture, and the links to a moment lead to its words on the road', async ({ browser, baseURL, run }) => {
  const data = run('three')
  const context = await browser.newContext({ baseURL, javaScriptEnabled: false })
  const page = await context.newPage()
  await page.goto('/')
  await expect(page.locator('.sides')).toBeVisible()
  await expect(page.locator('.sides')).toHaveAttribute('aria-label', new RegExp(`after ${shown(data.pause_ms)} ms\\. With virtax alone no other one comes in this time\\.$`))
  await expect(slider(page)).toBeHidden()
  await expect(page.locator('.moment')).toBeHidden()
  for (const [hash, words] of [['#silence', `No answer for ${shown(data.pause_ms)} ms.`], ['#answer', 'Machines run again']] as const) {
    await page.goto(`/${hash}`)
    const part = page.locator('.steps > li').filter({ has: page.locator(hash) })
    const box = (await part.boundingBox())!
    expect(box.y, hash).toBeGreaterThanOrEqual(0)
    expect(box.y, hash).toBeLessThan(400)
    await expect(part).toContainText(words)
  }
  await context.close()
})

test('a finger can drag the slider, and a finger that goes up still moves the page', async ({ browser, baseURL, run, browserName }) => {
  test.skip(browserName !== 'chromium', 'only Chromium lets a test move a finger')
  const data = run('three')
  const [from, to] = data.silences.find(([a, b]) => b - a === data.pause_ms)!
  const context = await browser.newContext({ baseURL, viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true })
  const page = await context.newPage()
  await page.goto('/')
  await expect(slider(page)).toBeEnabled({ timeout: 10_000 })
  // Before the press the count comes to rest at the crash.
  await page.waitForTimeout(2500)
  const cdp = await context.newCDPSession(page)
  const touch = (type: string, points: { x: number; y: number }[]) => cdp.send('Input.dispatchTouchEvent', { type: type as 'touchStart', touchPoints: points })
  const start = await placeOf(page, Number(await slider(page).inputValue()))
  const goal = await placeOf(page, (from + to) / 2)
  await touch('touchStart', [start])
  for (let i = 1; i <= 8; i++) await touch('touchMove', [{ x: start.x + ((goal.x - start.x) * i) / 8, y: start.y + i / 2 }])
  await touch('touchEnd', [])
  await expect(here(page)).toHaveText(/^No answer for /)
  expect(await page.evaluate(() => scrollY)).toBe(0)
  await touch('touchStart', [{ x: goal.x + 90, y: goal.y }])
  for (let i = 1; i <= 8; i++) await touch('touchMove', [{ x: goal.x + 90, y: goal.y - i * 30 }])
  await touch('touchEnd', [])
  await expect.poll(() => page.evaluate(() => scrollY)).toBeGreaterThan(20)
  await context.close()
})
