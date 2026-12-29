// The page on which the visitor's own browser counts the hundred crashes. What the counter itself finds is in count.test.ts.
import type { Page } from '@playwright/test'
import { readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { gzipSync } from 'node:zlib'
import known from '../src/count/recording.json' with { type: 'json' }
import { count, ms, type Result } from '../src/count/counter.ts'
import { numbersIn, unknown } from './numbers.ts'
import { dist, expect, said, shown, test } from './serve.ts'
import { packed, recording } from './recording.ts'

const repo = join(import.meta.dirname, '..', '..')
const files = ['panics.txt', 'asks.txt.gz', 'listens.txt.gz']
// Read when a test asks for it. tests/recording.setup.ts makes the files, and a fresh clone has none while its tests are listed.
let whole: Result
let good: string
test.beforeAll(() => {
  whole = count(recording())
  good = `No. The caller got ${shown(whole.asks.lines)} lines by asking and ${shown(whole.listens.lines)} by listening, each once and in order, from one start of the machine.`
})
const verdict = (page: Page) => page.getByRole('status')

async function counted(page: Page): Promise<void> {
  await page.goto('/count/')
  await page.getByRole('button', { name: 'Check the recording' }).click()
  await expect(verdict(page)).toHaveText(good, { timeout: 20_000 })
}

test('the page says what happened before anything is loaded, and the answer comes with the click', async ({ page, context, baseURL }) => {
  const asked: string[] = []
  const wrong: string[] = []
  page.on('pageerror', (error) => wrong.push(error.message))
  context.on('request', (request) => asked.push(request.url().replace(baseURL!, '')))
  await page.goto('/count/', { waitUntil: 'networkidle' })
  await expect(page).toHaveTitle('Did 100 crashes of two virtual servers lose a line? As You Were')
  await expect(page.locator('h1')).toHaveText('Did 100 crashes of two virtual servers lose a line?')
  await expect(page.locator('.lead')).toHaveText('A caller held two connections to one virtual machine while the two virtual servers under it crashed 100 times.')
  const bytes = files.reduce((sum, name) => sum + statSync(join(dist, 'hundred', name)).size, 0)
  await expect(page.locator('#hint')).toHaveText(`Your browser loads ${(bytes / 1e6).toFixed(2)} MB and looks for lines that are missing, repeated or out of order. Nothing is sent back.`)
  for (const id of ['board', 'proof', 'spoil']) await expect(page.locator(`#${id}`)).toBeHidden()
  await expect(verdict(page)).toBeEmpty()
  expect(asked.length).toBeGreaterThan(4)
  expect(asked.filter((url) => /hundred|worker/.test(url))).toEqual([])

  // Drawn crash by crash, and said once.
  await page.evaluate(() => {
    const log = { steps: 0, said: 0 }
    Object.assign(window, { log })
    new MutationObserver(() => document.querySelector('#result')!.textContent && log.said++).observe(document.querySelector('#result')!, { childList: true })
    new MutationObserver((all) => all.forEach(({ addedNodes }) => (log.steps += addedNodes.length))).observe(document.querySelector('#bars')!, { childList: true })
  })
  await page.getByRole('button', { name: 'Check the recording' }).click()
  await expect(verdict(page)).toHaveText(good, { timeout: 20_000 })
  expect(await page.evaluate(() => (window as unknown as { log: object }).log)).toEqual({ steps: whole.pairs.length, said: 1 })
  expect(asked.filter((url) => url.startsWith('/hundred/')).sort()).toEqual(files.map((name) => `/hundred/${name}`).sort())
  await expect(page.locator('dd')).toHaveText([shown(whole.counts.lines), '0', '0', '0', '1'])
  await expect(page.locator('dd.fault')).toHaveCount(0)
  expect(wrong).toEqual([])
})

test('the page shows how much has arrived while the last file waits, then counts', async ({ page, context }) => {
  const bytes = files.slice(0, 2).reduce((sum, name) => sum + packed(name).length, 0)
  const total = ((bytes + packed('listens.txt.gz').length) / 1e6).toFixed(1)
  let release!: () => void
  const wait = new Promise<void>((done) => { release = done })
  for (const name of files)
    await context.route(`**/${name}`, async (route) => {
      if (name === 'listens.txt.gz') await wait
      const body = packed(name)
      await route.fulfill({ body, headers: { 'Content-Length': String(body.length) } })
    })
  await page.goto('/count/')
  const hint = page.locator('#hint')
  const ready = await hint.innerText()
  const history = await hint.evaluateHandle((element) => {
    const words: string[] = []
    new MutationObserver(() => words.push(element.textContent!)).observe(element, { childList: true })
    return words
  })
  try {
    await page.locator('#run').click()
    await expect(hint).toHaveText(`Loading the recording: ${(bytes / 1e6).toFixed(1)} MB so far.`)
    await expect(verdict(page)).toBeEmpty()
  } finally {
    release()
  }
  await expect(verdict(page)).toHaveText(good, { timeout: 20_000 })
  const words = await history.jsonValue()
  expect(words).toContain(`Loading the recording: ${total} of ${total} MB.`)
  expect(words).toContain('Counting the lines.')
  await expect(hint).toHaveText(ready)
})

for (const [width, height] of [[1440, 900], [768, 1024], [414, 896], [390, 844]] as const)
  test(`at ${width} x ${height} the answer stands over the bars, in the window in which the button was pressed`, async ({ page }) => {
    await page.setViewportSize({ width, height })
    await counted(page)
    expect(await page.evaluate(() => scrollY)).toBe(0)
    await expect(verdict(page)).toBeInViewport({ ratio: 1 })
    const [answer, board] = await Promise.all(['#result', '#board'].map(async (part) => (await page.locator(part).boundingBox())!))
    expect(answer!.y + answer!.height).toBeLessThanOrEqual(board!.y)
    // It stays in sight down to the buttons that spoil a line, so that what the page finds can be read where it was asked.
    await page.locator('#restore').scrollIntoViewIfNeeded()
    await expect(verdict(page)).toBeInViewport({ ratio: 1 })
    // Nothing that can be pressed lies under it.
    for (const button of await page.locator('#spoil :is(button, input, select)').all()) {
      await button.focus()
      const free = await button.evaluate((el) => {
        const { left, right, top, bottom } = el.getBoundingClientRect()
        return el.contains(document.elementFromPoint((left + right) / 2, (top + bottom) / 2))
      })
      expect.soft(free, (await button.textContent())!).toBe(true)
    }
    // And it does not go along over the end of the page.
    await page.evaluate(() => scrollTo(0, document.documentElement.scrollHeight))
    const foot = (await page.locator('main > footer').boundingBox())!
    const last = (await verdict(page).boundingBox())!
    expect(last.y + last.height).toBeLessThanOrEqual(Math.max(foot.y, 0) + 1)
  })

test('while the crashes are drawn the bars stay at their place, and the answer comes into the room over them', async ({ page }) => {
  for (const [width, height] of [[1440, 900], [390, 844]] as const) {
    await page.setViewportSize({ width, height })
    await page.goto('/count/')
    await page.evaluate(() => {
      const tops = new Set<number>()
      Object.assign(window, { tops })
      const look = (): void => {
        const board = document.querySelector<HTMLElement>('#board')!
        if (!board.hidden) tops.add(Math.round(board.getBoundingClientRect().top))
        requestAnimationFrame(look)
      }
      look()
    })
    await page.getByRole('button', { name: 'Check the recording' }).click()
    await expect(verdict(page)).toHaveText(good, { timeout: 20_000 })
    await page.waitForTimeout(200)
    const tops = await page.evaluate(() => [...(window as unknown as { tops: Set<number> }).tops])
    expect(tops.length, String(width)).toBeGreaterThan(0)
    expect(Math.max(...tops) - Math.min(...tops), `${width}: ${tops.join(', ')}`).toBeLessThanOrEqual(2)
  }
})

test('every number on it is in what the other counter said, in the plan or in the size of the files', async ({ page }) => {
  await counted(page)
  const read = (path: string): string => readFileSync(join(repo, path), 'utf8').replace(/,(?=\d{3})/g, '')
  const from = { numbers: new Set(numbersIn([read('results/hundred/hundred-1/second-count.txt'), read('results/hundred/hundred-1/rounds.txt'), read('results/hundred/orders.txt')].join('\n'))), ids: [read('results/hundred/orders.txt').match(/\b[0-9a-f]{40}\b/)![0]] }
  const own = [
    /loads (\S+) MB/.exec((await page.locator('#hint').textContent())!)![1]!, // the size, held against the files above
    '256', // SHA-256
    '25', '75', // marks of the axis
    String(whole.asks.lines + whole.listens.lines), // the sum of two that are there
  ]
  const text = await said(page)
  expect(numbersIn(text).length).toBeGreaterThan(10)
  expect(unknown(text, from).filter((n) => !own.includes(n))).toEqual([])
})

test('the two silences of each crash can be read with the keyboard, and are the ones that the loop wrote down', async ({ page }) => {
  await counted(page)
  await expect(page.locator('#bars i')).toHaveCount(2 * whole.pairs.length)
  await page.locator('#run').focus()
  await page.keyboard.press('Tab')
  const slider = page.getByRole('slider', { name: 'Crash' })
  await expect(slider).toBeFocused()
  for (const [key, n] of [['End', whole.pairs.length], ['Home', 1], ['ArrowRight', 2]] as const) {
    await slider.press(key)
    const { server, asks, listens } = whole.pairs[n - 1]!
    await expect(slider).toHaveAttribute('aria-valuetext', `Crash ${n} (${server}), asks ${shown(ms(asks))} ms, listens ${shown(ms(listens))} ms`)
    await expect(page.locator('figcaption')).toContainText(`Crash ${n} (${server})`)
    await expect(page.locator('.legend b')).toHaveText([`${shown(ms(asks))} ms`, `${shown(ms(listens))} ms`])
  }
  // The pointer reads them too.
  const box = (await slider.boundingBox())!
  await page.mouse.move(box.x + box.width * 0.995, box.y + box.height / 2)
  await expect(page.locator('#readout')).toHaveText(`Crash ${whole.pairs.length} (${whole.pairs.at(-1)!.server})`)
})

test('the files are compared with the hashes in the repository, and each link leads to the commit that holds its file', async ({ page }) => {
  await counted(page)
  await page.locator('#proof summary').click()
  await expect(page.locator('.hashes code')).toHaveText([known.asks, known.asks, known.listens, known.listens, known.panics, known.panics])
  // The way to the front of the repository is on every page (code.spec.ts).
  const links = await page.locator('main a[href^="https"]:not(nav a)').evaluateAll((all) => all.map((a) => a.getAttribute('href')!))
  expect(links.length).toBeGreaterThan(8)
  for (const link of links) {
    const [, kind, path] = /^https:\/\/github\.com\/[^/]+\/[^/]+\/(blob|tree)\/[0-9a-f]{40}\/(.+)$/.exec(link)!
    expect(statSync(join(repo, path!)).isDirectory(), link).toBe(kind === 'tree')
  }
})

for (const [width, height, colorScheme, reducedMotion] of [[1440, 900, 'light', 'no-preference'], [375, 812, 'dark', 'reduce']] as const)
  test(`at ${width} px, ${colorScheme}, one line can be spoiled and put back, and nothing more is loaded`, async ({ page, context }) => {
    await page.setViewportSize({ width, height })
    await page.emulateMedia({ colorScheme, reducedMotion })
    await counted(page)
    const asked: string[] = []
    context.on('request', (request) => asked.push(request.url()))
    const middle = Math.ceil(whole.asks.last / 2)
    const spoil = async (kind: string, line: number, caller: string, reason: string, field: string, value: string): Promise<void> => {
      await page.getByRole('button', { name: kind }).press('Enter')
      await expect(verdict(page)).toHaveText(`Line ${shown(line)} ${reason} (caller ${caller}).`)
      await expect(page.locator(`#${field}`)).toHaveText(value)
      await expect(page.locator(`#${field}`)).toHaveClass('fault')
      await expect(verdict(page)).toBeInViewport()
      await page.getByRole('button', { name: 'Restore the copy' }).press('Enter')
      await expect(verdict(page)).toHaveText(good)
      await expect(page.locator('dd.fault')).toHaveCount(0)
    }
    await expect(page.locator('#line')).toHaveValue(String(middle))
    await spoil('Remove the line', middle, 'asks', 'is missing', 'missing', '1')
    await spoil('Repeat the line', middle, 'asks', 'came twice', 'twice', '1')
    await spoil('Change the start', middle, 'asks', 'names another start of the machine', 'starts', '2')
    await page.locator('#side').selectOption('listens')
    await page.locator('#line').fill(String(whole.listens.last))
    await spoil('Remove the line', whole.listens.last, 'listens', 'is missing', 'missing', '1')
    // A line that is not there cannot be chosen.
    await page.locator('#line').fill(String(whole.listens.last + 1))
    await page.getByRole('button', { name: 'Remove the line' }).click()
    expect(await page.locator('#line').evaluate((el) => (el as HTMLInputElement).validity.rangeOverflow)).toBe(true)
    await expect(verdict(page)).toHaveText(good)
    expect(asked).toEqual([])
  })

test('nothing of it can be pushed sideways at any width, also with the hashes open', async ({ page }) => {
  await counted(page)
  await page.locator('#proof summary').click()
  for (const width of [1920, 1280, 1024, 850, 768, 681, 480, 390, 375, 360, 320]) {
    await page.setViewportSize({ width, height: 800 })
    expect.soft(await page.evaluate(() => document.documentElement.scrollWidth), `at ${width} px`).toBe(width)
  }
})

for (const [what, answer, words] of [
  ['is missing', () => ({ status: 404, body: 'not found' }), 'The browser could not read the recording.'],
  ['ends in the middle', () => ({ body: packed('listens.txt.gz').subarray(0, 100_000) }), 'The browser could not read the recording.'],
  ['is another one', () => ({ body: gzipSync('different text') }), 'The recording differs from the files in the repository.'],
] as const)
  test(`when a file of the recording ${what}, the page says so and gives no answer, also after a good count`, async ({ page, context }) => {
    await counted(page)
    await context.route('**/listens.txt.gz', (route) => route.fulfill(answer()))
    await page.locator('#run').click()
    await expect(verdict(page)).toHaveText(words)
    for (const id of ['board', 'proof', 'spoil']) await expect(page.locator(`#${id}`)).toBeHidden()
    // It can be tried again.
    await context.unroute('**/listens.txt.gz')
    await page.locator('#run').click()
    await expect(verdict(page)).toHaveText(good, { timeout: 20_000 })
  })

test('a host that unpacks the files on their way does no harm', async ({ page, context }) => {
  const data = recording()
  for (const name of ['asks', 'listens'] as const) await context.route(`**/${name}.txt.gz`, (route) => route.fulfill({ body: data[name] }))
  await counted(page)
})

test('without the script of the page, or without its counter, the page says what does not work', async ({ page, context, browser, baseURL }) => {
  await context.route('**/assets/worker*.js', (route) => route.abort())
  await page.goto('/count/')
  await expect(page.locator('.missing')).toBeHidden()
  await page.locator('#run').click()
  await expect(verdict(page)).toHaveText('The browser could not finish the count.')
  await context.route('**/assets/*.js', (route) => route.abort())
  await page.reload()
  await expect(page.getByRole('alert')).toHaveText('The script of this page could not be loaded, so it cannot count. Load the page again')
  await expect(page.getByRole('button')).toHaveCount(0)

  const plain = await browser.newContext({ javaScriptEnabled: false, baseURL })
  const still = await plain.newPage()
  await still.goto('/count/')
  await expect(still.getByRole('link', { name: 'the recordings' })).toBeVisible()
  await expect(still.getByRole('button')).toHaveCount(0)
  await expect(still.getByRole('alert')).toHaveCount(0)
  await plain.close()
})

test('the first page and the proof lead to it, and it leads back', async ({ page }) => {
  // The first page plays a crash of a real server, and the page behind this link counts other ones. So each link says of which servers.
  // The number that both pages say in words.
  const facts = JSON.parse(readFileSync(join(repo, 'results', 'facts.json'), 'utf8')) as Record<string, { value: number; n: number }>
  expect(facts['hundred-held']).toMatchObject({ value: 100, n: 100 })
  for (const [path, part, words] of [['/', '.after', 'count a test on virtual servers'], ['/', '.close', 'count a test on virtual servers'],
    ['/evidence/', 'nav', 'Count a test on virtual servers'], ['/evidence/', 'section', 'Count the lines in your own browser']] as const) {
    await page.goto(path)
    // Both of the first page are out of sight here: one comes with the result, and one is at the end of the road. road.spec.ts goes there.
    const link = page.locator(part).getByRole('link', { name: words, includeHidden: true })
    await expect(link).toHaveCount(1)
    await page.goto(new URL((await link.getAttribute('href'))!, page.url()).href)
    await expect(page.locator('h1')).toHaveText('Did 100 crashes of two virtual servers lose a line?')
  }
  await page.getByRole('link', { name: 'As You Were' }).click()
  await expect(page.locator('.stage')).toBeVisible()
})
