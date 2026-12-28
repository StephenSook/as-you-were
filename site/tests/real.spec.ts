// The second button of the first page: to the crash of a real server, and back.
import { expect, test } from './serve.ts'

test('the second button leads to the crash of a real server, and there the same place leads back', async ({ page, run }) => {
  await page.goto('/')
  await expect(page.locator('html[data-loader="done"]')).toBeAttached({ timeout: 10_000 })
  const way = page.locator('.other a:visible')
  await expect(way).toHaveCount(1)
  // This is the made-up sample, and nothing of it was recorded.
  await expect(way).toHaveText('A crash of the real server')
  await way.click()
  await expect(page).toHaveURL(/\/\?run=real$/)
  await expect(page.locator('.stage[data-run="real"] .crash')).toBeEnabled()
  await expect(page.locator('h1')).toHaveText('A real server crashes, and its machine goes on.')
  await expect(way).toHaveCount(1)
  await expect(way).toHaveText('A crash of three virtual servers')
  expect(run('three').servers).toBe(3)
  await way.click()
  await expect(page.locator('.stage[data-run="three"] .crash')).toBeEnabled()
  // From the one virtual server the way leads to the real one too.
  await page.goto('/?run=one')
  await expect(page.locator('.stage[data-run="one"] .crash')).toBeEnabled()
  await expect(way).toHaveText('A crash of the real server')
})

test('without scripts the way leads to where the real server is shown without them', async ({ browser, baseURL }) => {
  const context = await browser.newContext({ baseURL, javaScriptEnabled: false })
  const page = await context.newPage()
  await page.goto('/')
  await page.locator('.other a:visible').click()
  await expect(page).toHaveURL(/\/evidence\/#real$/)
  await expect(page.locator('#real h2')).toBeInViewport()
  await context.close()
})
