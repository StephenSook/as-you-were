// The live page in a browser. Its news come from live-example.json and live-stopped.json, which tests/live/now.py makes, and nothing here asks another computer.
// What the page says at which time is in live.test.ts.
import type { Page } from '@playwright/test'
import { newsURL, slots } from '../src/live/data.ts'
import example from './live-example.json' with { type: 'json' }
import halted from './live-stopped.json' with { type: 'json' }
import { expect, folder, inFolder, test } from './serve.ts'

test.use({ built: inFolder, base: folder })
test.skip(!!process.env.BASE, 'BASE names one built page, and it lies where it lies')

type Its = Record<string, unknown> & { rounds: Record<string, unknown>[] }
const its = (more: object = {}): Its => ({ ...structuredClone(example), ...more })
const planned = (n: number, word = 'planned'): string[] => Array(n).fill(word)
const words = (page: Page) => page.locator('tbody td > :first-child')

// Opens the page a minute after the news were made. `news` gives the body of the answer, or null when the host does not answer. The answer comes a
// little late, as from a real host. So a test that moves the clock before the page has handled it fails each time and not once in a while.
async function open(page: Page, news: () => unknown = its, time = Date.parse(example.at_utc) + 60_000): Promise<string[]> {
  const asked: string[] = []
  page.on('request', (request) => asked.push(request.url()))
  await page.clock.install({ time: time - 1000 })
  await page.clock.pauseAt(time)
  await page.route((url) => url.hostname !== '127.0.0.1', async (route) => {
    const body = news()
    await new Promise((done) => setTimeout(done, 30))
    return route.request().url() !== newsURL || body === null ? route.abort() : route.fulfill({ contentType: 'text/plain', body: typeof body === 'string' ? body : JSON.stringify(body) })
  })
  await page.goto('./live/')
  return asked
}

// The page sets the time of its next try when it has handled the answer, and that is later than its request. A clock that is moved in between passes
// that minute for nothing, and the next try never comes. So this goes a minute on and waits until the page has set the time once more.
async function minutes(page: Page): Promise<() => Promise<void>> {
  await page.evaluate(() => {
    const [real, its] = [window.setTimeout, Object.assign(window, { nextTries: 0 })]
    window.setTimeout = ((does: () => void, ms?: number) => {
      if (ms === 60_000) its.nextTries++
      return real(does, ms)
    }) as typeof window.setTimeout
  })
  let gone = 0
  return async () => {
    await page.clock.runFor(60_000)
    gone++
    await expect.poll(() => page.evaluate(() => (window as unknown as { nextTries: number }).nextTries), { intervals: [20] }).toBe(gone)
  }
}

test('it shows the news, the round that is played now, and each crash of the plan', async ({ page }) => {
  await open(page)
  await expect(page.getByRole('status')).toHaveText('Live, last news 20:10 UTC')
  await expect(page.locator('h1')).toHaveText('I crash a real server every two hours.')
  await expect(page.getByText('News can reach this page up to 10 minutes late.')).toBeVisible()
  await expect(page.locator('#after')).toHaveText('The hand-in closes on 2 January at 22:59 UTC. Crashes from 22:00 UTC on that day are not in the commit that is judged: their results are only on this page and in its data file.')
  await expect(words(page)).toHaveText(['HELD', 'LOST', 'NOT HELD', 'NOT BEGUN', 'being played', ...planned(28)])
  await expect(page.locator('tbody th')).toHaveText(slots.map((slot) => new Date(slot).toISOString().slice(0, 16).replace('T', ' ')))
  await expect(page.locator('tbody td').nth(1)).toContainText('longest silence not known, 2 of 3 connections open, missing numbers not known')
  await expect(page.locator('#tally')).toHaveText('Rounds begun so far: 3. HELD: 1. NOT HELD: 1. LOST: 1.')
  await expect(page.locator('#latest')).toContainText('2027-01-01 16:00 UTC: NOT HELD')
  expect(await page.locator('#console').textContent()).toBe(example.rounds[2]!.console.join('\n'))
  await expect(page.locator('[role="alert"]:visible, #stopped:visible, #paused:visible')).toHaveCount(0)
  // The clock goes on by itself.
  await expect(page.locator('#next')).toHaveText('Next planned crash: 2027-01-01 22:00 UTC, in 01:49:00')
  await page.clock.runFor(1000)
  await expect(page.getByRole('timer')).toHaveText('01:48:59')
})

test('it asks one other address and no more, keeps nothing, and has nothing to press', async ({ page, context, baseURL }) => {
  const asked = await open(page)
  await expect(page.getByRole('status')).toHaveText(/^Live/)
  await page.clock.runFor(61_000)
  await expect.poll(() => asked.filter((url) => url === newsURL).length).toBe(2)
  expect(asked.length).toBeGreaterThan(4)
  expect(asked.filter((url) => !url.startsWith(baseURL!) && url !== newsURL)).toEqual([])
  expect([await context.cookies(), await page.evaluate(() => localStorage.length + sessionStorage.length)]).toEqual([[], 0])
  await expect(page.locator('button, input, select, textarea, form, iframe')).toHaveCount(0)
})

test('after two losses in a row it says why it stopped, and that no other crash will be played', async ({ page }) => {
  await open(page, () => halted, Date.parse(halted.at_utc) + 60_000)
  await expect(page.getByRole('status')).toHaveText('Ended')
  await expect(page.locator('h1')).toHaveText('I crashed a real server every two hours, until I stopped.')
  await expect(page.locator('#after')).toBeHidden()
  await expect(page.locator('#stopped')).toHaveText('I stopped the crashes: two rounds in a row were lost.')
  await expect(words(page)).toHaveText(['HELD', 'LOST', 'LOST', 'not played: I stopped', ...planned(29, 'will not be played: I stopped')])
  await expect(page.locator('#tally')).toHaveText('Rounds begun so far: 3. HELD: 1. NOT HELD: 0. LOST: 2.')
  await expect(page.locator('#next')).toBeHidden()
})

test('when a safety check stops it, the last round is being judged, and its word still comes', async ({ page }) => {
  const news = its({ state: 'ended', stopped: 'a safety check failed: the server\'s hardware reported a fault', playing: null, judging: example.playing })
  await open(page, () => news)
  await expect(page.getByRole('status')).toHaveText('Ended')
  await expect(page.locator('#stopped')).toHaveText("I stopped the crashes: a safety check failed: the server's hardware reported a fault.")
  await expect(words(page)).toHaveText(['HELD', 'LOST', 'NOT HELD', 'NOT BEGUN', 'being judged', ...planned(28, 'will not be played: I stopped')])
  await expect(page.locator('#next')).toBeHidden()
  news.judging = null
  news.rounds.push({ ...example.rounds[1], slot_utc: example.playing, files: 'results/live-1/round-5' })
  news.lost = 2
  await page.clock.runFor(60_000)
  await expect(words(page).nth(4)).toHaveText('LOST')
})

test('a pause says why, and the crashes that are to come stay planned', async ({ page }) => {
  await open(page, () => its({ state: 'paused' }))
  await expect(page.getByRole('status')).toHaveText('Paused')
  await expect(page.locator('#paused')).toContainText('My own computer does not answer.')
  await expect(words(page).last()).toHaveText('planned')
})

test('news grow old on an open page, and the end of the plan comes without news too', async ({ page }) => {
  let there = true
  await open(page, () => (there ? its() : null))
  await expect(page.getByRole('status')).toHaveText(/^Live/)
  there = false
  await page.clock.fastForward(19 * 60_000)
  await expect(page.getByRole('status')).toHaveText('No news since 2027-01-01 20:10 UTC')
  await expect(page.locator('#fault')).toHaveText('The data could not be loaded. This page tries again every minute.')
  await expect(words(page)).toHaveText(['HELD', 'LOST', 'NOT HELD', 'NOT BEGUN', 'no news', ...planned(28)])
  await page.clock.fastForward(60 * 3_600_000)
  await expect(page.getByRole('status')).toHaveText('Ended')
  await expect(words(page).last()).toHaveText('no news')
})

test('after the end of the plan it asks on until the last news are there, and then no more', async ({ page }) => {
  const [end, done] = [Date.parse('2027-01-04T06:00:00Z'), its({ state: 'ended', playing: null, at_utc: '2027-01-04T05:55:00Z' })]
  let news = its()
  const asked = await open(page, () => news, end - 30_000)
  const times = () => asked.filter((url) => url === newsURL).length
  await expect(words(page).nth(1)).toHaveText('LOST')
  const minute = await minutes(page)
  for (const n of [2, 3, 4]) {
    await minute()
    expect(times()).toBe(n)
  }
  await expect(page.getByRole('status')).toHaveText('Ended')
  news = its({ ...done, rounds: [...example.rounds, { ...example.rounds[0], slot_utc: '2027-01-04T04:00:00Z', files: 'results/live-1/round-33' }] })
  await page.clock.runFor(60_000)
  await expect(words(page).last()).toHaveText('HELD')
  await page.clock.runFor(180_000)
  expect(times()).toBe(5)
})

test('when they never come it gives up after an hour, and does not say then that it tries again', async ({ page }) => {
  const asked = await open(page, () => null, Date.parse('2027-01-04T06:00:00Z'))
  const times = () => asked.filter((url) => url === newsURL).length
  await expect(page.locator('#fault')).toHaveText('The data could not be loaded. This page tries again every minute.')
  const minute = await minutes(page)
  for (let n = 2; n <= 60; n++) {
    await minute()
    expect(times()).toBe(n)
  }
  // The last try sets no time any more. The page says that instead.
  await page.clock.runFor(60_000)
  await expect(page.locator('#fault')).toHaveText('The data could not be loaded.')
  await page.clock.runFor(180_000)
  expect(times()).toBe(61)
})

for (const [name, body] of [['is broken off', JSON.stringify(example).slice(0, 900)], ['has a field that is none', JSON.stringify(its({ note: 1 }))], ['hides a loss', JSON.stringify(its({ lost: 0 }))]] as const)
  test(`of a file that ${name} it shows nothing but that it is not readable`, async ({ page }) => {
    let now: string | Its = body
    await open(page, () => now)
    await expect(page.getByRole('alert')).toHaveText('The data is not readable')
    await expect(page.getByRole('status')).toHaveText('No news')
    await expect(words(page)).toHaveText([...planned(5, 'no news'), ...planned(28)])
    await expect(page.locator('#latest, #next, #tally').filter({ visible: true })).toHaveCount(0)
    // The next one is whole. After that a broken one, or an older one, takes nothing away again.
    now = its()
    await page.clock.runFor(60_000)
    await expect(page.locator('#fault')).toBeHidden()
    await expect(words(page).nth(1)).toHaveText('LOST')
    now = body
    await page.clock.runFor(60_000)
    await expect(page.getByRole('alert')).toHaveText('The data is not readable')
    await expect(words(page).nth(1)).toHaveText('LOST')
    now = its({ at_utc: '2027-01-01T13:00:00Z', playing: null, lost: 0, rounds: [example.rounds[0]] })
    await page.clock.runFor(60_000)
    await expect(page.locator('#fault')).toBeHidden()
    await expect(words(page).nth(1)).toHaveText('LOST')
  })

test('what comes with the data stays text', async ({ page }) => {
  const [line, news] = ['<img src="/unexpected.png"><b>x</b>', its({ state: 'ended', stopped: '<i>why</i>', playing: null })]
  news.rounds[2]!.console = [line]
  const asked = await open(page, () => news)
  await expect(page.locator('#console')).toHaveText(line)
  await expect(page.locator('#stopped')).toHaveText('I stopped the crashes: <i>why</i>.')
  await expect(page.locator('main :is(img, b, i)')).toHaveCount(0)
  expect(asked.filter((url) => url.includes('unexpected'))).toEqual([])
})

test('the folder of a round is a name and no link, because its files are not there yet, and each link leads somewhere', async ({ page, baseURL }) => {
  await open(page)
  await expect(page.locator('#files')).toHaveText('The raw files come into results/live-1/round-3 when the judging is over.')
  const ways = await page.locator('a').evaluateAll((all) => all.map((a) => (a as HTMLAnchorElement).href))
  expect(ways.filter((to) => to.includes('/round-'))).toEqual([])
  const own = ways.filter((to) => to.startsWith(baseURL!))
  expect(own).toEqual([baseURL!, `${baseURL}how/`, `${baseURL}evidence/`])
  for (const to of own) expect((await page.request.get(to)).status(), to).toBe(200)
  const others = ways.filter((to) => !to.startsWith(baseURL!))
  expect(others[0]).toBe('https://github.com/StephenSook/as-you-were')
  expect(others[1]).toMatch(/^https:\/\/github\.com\/StephenSook\/as-you-were\/blob\/[0-9a-f]{40}\/results\/live-1\/before\.md#the-words$/)
  expect(others[2]).toMatch(/^https:\/\/github\.com\/StephenSook\/as-you-were\/blob\/[0-9a-f]{40}\/results\/live-1\/changes\.txt$/)
  expect(others).toHaveLength(3)
  await expect(page.getByRole('link', { name: 'What I added to it' })).toHaveAttribute('href', others[2]!)
  const sign = await page.locator('head > link[rel="icon"]').evaluate((link: HTMLLinkElement) => link.href)
  expect([sign, (await page.request.get(sign)).status()]).toEqual([`${baseURL}favicon.svg`, 200])
})

test('without scripts, and when its script does not come, it shows the plan and says that this is all', async ({ page, browser, baseURL }) => {
  const plain = await browser.newContext({ javaScriptEnabled: false, baseURL })
  const still = await plain.newPage()
  await still.goto('./live/')
  // The texts of a noscript are left out by every locator that looks for words, so this is what stands on the page.
  expect(await still.locator('main').innerText()).toContain('With scripts off, this page shows only the schedule.')
  await expect(words(still)).toHaveText(planned(33))
  await expect(still.locator('h1')).toHaveText('I crash a real server every two hours.')
  expect(await still.title()).toBe('A real server crashes every two hours: As You Were, live')
  expect(await still.locator('main').innerHTML()).not.toContain('<!--live')
  await plain.close()
  await page.route('**/assets/*.js', (route) => route.abort())
  await page.goto('./live/')
  await expect(page.getByRole('alert')).toHaveText('The script of this page could not be loaded, so it shows only the schedule.')
})

test('on each screen the way to the code is in the first window, and nothing can be pushed sideways', async ({ page }) => {
  const news = its({ state: 'ended', stopped: 'a safety check failed: a port of a machine was open to others, or may have been', playing: null, judging: example.playing })
  await open(page, () => news)
  await expect(page.getByRole('status')).toHaveText('Ended')
  const code = page.getByRole('link', { name: 'Code', exact: true })
  for (const [width, height] of [[1920, 1080], [1440, 900], [768, 1024], [390, 844], [360, 740], [320, 568]] as const) {
    await page.setViewportSize({ width, height })
    const box = (await code.boundingBox())!
    expect.soft(box.y + box.height, `${width} x ${height}`).toBeLessThanOrEqual(height)
    expect.soft(Math.min(box.width, box.height), `${width} x ${height}`).toBeGreaterThanOrEqual(24)
    expect.soft(await page.evaluate(() => { scrollTo(500, scrollY); return scrollX }), `${width} px`).toBe(0)
  }
})
