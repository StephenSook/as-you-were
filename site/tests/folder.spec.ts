// The page as GitHub Pages has it: in a folder of a host that has other sites too. A link that begins at the root of the
// host works on every other build of these tests, and leads nowhere there.
import type { Page } from '@playwright/test'
import { expect, folder, inFolder, shown, still, test } from './serve.ts'

test.use({ built: inFolder, base: folder })
test.skip(!!process.env.BASE, 'BASE names one built page, and it lies where it lies')

// What the page asked outside its folder, what it did not get, and what it wrote into the console.
function hear(page: Page, own: string): { asked: number; wrong: string[] } {
  const heard = { asked: 0, wrong: [] as string[] }
  page.on('request', (request) => {
    heard.asked++
    if (!request.url().startsWith(own) && !/^(data|blob):/.test(request.url())) heard.wrong.push(`asks ${request.url()}`)
  })
  page.on('response', (response) => response.status() >= 400 && heard.wrong.push(`${response.status()} for ${response.url()}`))
  page.on('console', (message) => ['error', 'warning'].includes(message.type()) && heard.wrong.push(message.text()))
  page.on('pageerror', (error) => heard.wrong.push(error.message))
  return heard
}

test('in a folder of the host the run plays, and its links lead through all pages and back', async ({ page, baseURL, run }) => {
  test.slow()
  const own = baseURL!
  expect(new URL(own).pathname).toBe(folder)
  const heard = hear(page, own)
  await page.goto('./')
  await page.locator('.crash').click({ timeout: 10_000 })
  await expect(page.locator('.after')).toBeVisible({ timeout: 15_000 })
  await expect(page.locator('.count')).toHaveText(shown(run('real-hundred').samples.at(-1)![1]), { timeout: 15_000 })
  await page.evaluate(() => scrollTo(0, document.documentElement.scrollHeight))
  await still(page)

  await page.locator('.close a').first().click()
  await expect(page).toHaveURL(`${own}evidence/`)
  await expect(page.locator('td.num').first()).toBeVisible()
  await page.locator('header nav').getByRole('link', { name: 'Count a test on virtual servers' }).click()
  await expect(page).toHaveURL(`${own}count/`)
  await page.locator('#run').click()
  await expect(page.locator('#result')).toHaveText(/^No\. /, { timeout: 20_000 })
  await page.locator('.name a').click()
  await expect(page).toHaveURL(own)
  await expect(page.locator('.crash')).toBeEnabled()
  // It has been here before, and the page knows that without keeping anything.
  await expect(page.locator('html')).toHaveAttribute('data-entrance', 'short')

  // The other runs are the same page with another file.
  await page.goto('./?run=three')
  await expect(page.locator('.stage[data-run="three"] .crash')).toBeEnabled({ timeout: 10_000 })
  expect(heard.asked).toBeGreaterThan(20)
  expect(heard.wrong).toEqual([])

  // The control: what lies beside the folder is not ours, and it is heard.
  await page.evaluate(() => fetch('/evidence/'))
  await expect.poll(() => heard.wrong).toContain(`asks ${new URL('/evidence/', own).href}`)
})

test('every link of every page to this host leads into the folder, to a page that is there', async ({ page, baseURL }) => {
  const own = baseURL!
  const ways = new Set<string>()
  for (const path of ['./', './?run=three', './?run=real', './?run=one', 'how/', 'evidence/', 'count/', 'no-such-page']) {
    await page.goto(path)
    const all = await page.locator('[href], [src]').evaluateAll((every) => every.flatMap((el) => ['href', 'src'].flatMap((name) => el.hasAttribute(name) ? new URL(el.getAttribute(name)!, el.baseURI).href : [])))
    const here = all.filter((to) => new URL(to).origin === new URL(own).origin)
    expect(here.length, path).toBeGreaterThan(2)
    expect(here.filter((to) => !to.startsWith(own)), path).toEqual([])
    for (const to of here) ways.add(to.split('#')[0]!)
  }
  for (const to of ways) expect((await page.request.get(to)).status(), to).toBe(200)
})

// A browser that finds no sign in the page asks the host for /favicon.ico. That is outside the folder, and nothing of ours is there.
test('every page names its own sign for the tab, and it is there', async ({ page, baseURL }) => {
  for (const path of ['./', 'how/', 'evidence/', 'count/', 'evidence/no/such/page']) {
    await page.goto(path)
    const sign = page.locator('head > link[rel="icon"]')
    await expect(sign, path).toHaveCount(1)
    const to = await sign.evaluate((link: HTMLLinkElement) => link.href)
    expect(to, path).toBe(new URL('favicon.svg', baseURL!).href)
    const answer = await page.request.get(to)
    expect([answer.status(), answer.headers()['content-type']]).toEqual([200, 'image/svg+xml'])
    expect(await page.evaluate(async (src) => { const img = new Image(); img.src = src; await img.decode(); return img.naturalWidth > 0 }, to), path).toBe(true)
  }
})

for (const path of ['no-such-page', 'evidence/no/such/page', 'count/no-such-page'])
  test(`the page for ${path}, which is not there, has its style and leads to the first page`, async ({ page, baseURL }) => {
    const answer = await page.goto(`./${path}`)
    expect(answer!.status()).toBe(404)
    await expect(page.locator('main')).toHaveText('This page does not exist. Go to the first page Code')
    // Without its style sheet a page has no ground of its own.
    expect(await page.locator('html').evaluate((html) => getComputedStyle(html).backgroundColor)).not.toBe('rgba(0, 0, 0, 0)')
    await page.locator('main a').first().click()
    await expect(page).toHaveURL(baseURL!)
    await expect(page.locator('.crash')).toBeEnabled({ timeout: 10_000 })
  })

test('who comes from another site of the same host has not seen the entrance', async ({ page, context, baseURL }) => {
  const other = new URL('/another-site/', baseURL!).href
  await context.route(other, (route) => route.fulfill({ contentType: 'text/html', body: `<a href="${folder}">As You Were</a>` }))
  await page.goto(other)
  await page.locator('a').click({ noWaitAfter: true })
  expect(await (await page.waitForFunction(() => document.documentElement.dataset.entrance)).jsonValue()).toBe('full')
})
