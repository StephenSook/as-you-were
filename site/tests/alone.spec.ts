// The page as it goes out needs nobody else: no login, no cookie, nothing from another address. And when a file of it is
// missing, it says which part does not work. The live page alone asks one other address, and tests/live.spec.ts holds it to that one.
import type { Page } from '@playwright/test'
import { expect, recorded, still, test } from './serve.ts'

test.use({ built: recorded })
test.skip(!!process.env.BASE, 'BASE names one built page, and it is the other one')

const paths = ['/', '/?run=three', '/?run=real', '/?run=one', '/evidence/', '/count/', '/no-such-page']

// Every address that the page asks, and every cookie that an answer wants to set.
function hear(page: Page): { asked: string[]; cookies: string[] } {
  const heard = { asked: [] as string[], cookies: [] as string[] }
  page.on('request', (request) => heard.asked.push(request.url()))
  page.on('response', async (response) => {
    const cookie = await response.headerValue('set-cookie').catch(() => null)
    if (cookie) heard.cookies.push(cookie)
  })
  return heard
}
const others = (asked: string[], own: string): string[] => asked.filter((url) => !url.startsWith(`${own}/`) && !/^(data|blob):/.test(url))

test('no page asks another address, sets a cookie, keeps anything in the browser, or wants a login', async ({ page, context, baseURL }) => {
  const heard = hear(page)
  for (const path of paths) {
    const answer = await page.goto(path)
    expect(answer!.status(), path).toBe(path === '/no-such-page' ? 404 : 200)
    if (path.startsWith('/?') || path === '/') {
      // Also while it plays, and all the way down the road.
      await page.locator('.crash').click({ timeout: 10_000 })
      await page.waitForTimeout(300)
      await page.evaluate(() => scrollTo(0, document.documentElement.scrollHeight))
      await still(page)
    }
    if (path === '/count/') {
      // It counts, and its two fields only choose a line of what is loaded: they are in no form and are sent nowhere.
      await page.locator('#run').click()
      await expect(page.locator('#result')).toHaveText(/^No\. /, { timeout: 20_000 })
      await expect(page.locator('input:not(#probe, #line)')).toHaveCount(0)
    } else {
      // The one field of a run is its slider: nothing can be typed there, and it is in no form.
      await expect(page.locator('input[type="range"]')).toHaveCount(path.startsWith('/?') || path === '/' ? 1 : 0)
      await expect(page.locator('input:not([type="range"])')).toHaveCount(0)
    }
    await expect(page.locator('form, textarea, iframe, object, embed')).toHaveCount(0)
    const kept = await page.evaluate(() => ({ cookie: document.cookie, local: Object.keys(localStorage), session: Object.keys(sessionStorage) }))
    expect(kept.cookie, path).toBe('')
    expect(kept.local, path).toEqual([])
    expect(kept.session, path).toEqual([])
  }
  expect(heard.asked.length).toBeGreaterThan(20)
  expect(others(heard.asked, baseURL!)).toEqual([])
  expect(heard.cookies).toEqual([])
  expect(await context.cookies()).toEqual([])

  // The control: a page that does ask another address is heard.
  await page.route('https://other.example/**', (route) => route.abort())
  await page.evaluate(() => {
    new Image().src = 'https://other.example/dot.png'
  })
  await expect.poll(() => others(heard.asked, baseURL!)).toEqual(['https://other.example/dot.png'])
})

test('when the script of the page cannot be loaded, the page says so, and all that needs no script is there', async ({ page }) => {
  await page.route('**/assets/*.js', (route) => route.abort())
  await page.goto('/')
  const notice = page.locator('[role="alert"]')
  await expect(notice).toContainText('The script of this page could not be loaded, so the button cannot play the run.')
  await expect(notice.locator('a')).toHaveAttribute('href', './')
  await expect(notice).toBeInViewport()
  await expect(page.locator('.crash')).toBeDisabled()
  await expect(page.locator('.label')).toBeVisible()
  await expect(page.locator('.road .events a').first()).toBeVisible()
})

test('when only the run that the link names is missing, the page names it and shows its own', async ({ page }) => {
  await page.route('**/data/real.json', (route) => route.fulfill({ status: 404, body: 'not found' }))
  await page.goto('/?run=real')
  await expect(page.locator('[role="alert"]')).toHaveText('The run "real" could not be loaded. This is the run "real-hundred".')
  await expect(page.locator('.stage[data-run="real-hundred"] .crash')).toBeEnabled()
})
