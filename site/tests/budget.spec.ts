// The rule, written before the first measurement: a cold load of the first page moves at most 700,000 bytes,
// and its first paint comes after at most 1,200 ms (median of 5 cold loads). The verdict is the one from the public address.
import type { Browser } from '@playwright/test'
import { expect, test } from './serve.ts'

const MAX_BYTES = 700_000
const MAX_PAINT_MS = 1200

async function coldLoad(browser: Browser, baseURL: string, heavier = 0): Promise<{ bytes: number; files: number; paint: number }> {
  const context = await browser.newContext({ baseURL })
  const page = await context.newPage()
  let planted = false
  if (heavier > 0) {
    // One script of the page grows by so many bytes that cannot be pressed small.
    await page.route('**/*.js', async (route) => {
      const answer = await route.fetch()
      if (planted) return route.fulfill({ response: answer })
      planted = true
      const filler = Array.from({ length: heavier / 8 }, () => Math.random().toString(36).slice(2, 9)).join('\n')
      await route.fulfill({ response: answer, body: `${await answer.text()}\n/*${filler}*/` })
    })
  }
  const wire = await context.newCDPSession(page)
  await wire.send('Network.enable')
  let bytes = 0
  let files = 0
  wire.on('Network.loadingFinished', (done) => {
    bytes += done.encodedDataLength
    files += 1
  })
  await page.goto('/', { waitUntil: 'networkidle' })
  const paint = await page.evaluate(() => performance.getEntriesByName('first-paint')[0]?.startTime ?? Infinity)
  await context.close()
  return { bytes, files, paint }
}

test('a cold load of the first page stays under the byte limit', async ({ browser, baseURL }) => {
  const load = await coldLoad(browser, baseURL!)
  console.log(`cold load: ${load.bytes} bytes in ${load.files} files, limit ${MAX_BYTES}`)
  expect(load.files).toBeGreaterThanOrEqual(4)
  expect(load.bytes).toBeGreaterThan(20_000)
  expect(load.bytes).toBeLessThanOrEqual(MAX_BYTES)
})

test('a planted file of 800 KB breaks the byte limit', async ({ browser, baseURL }) => {
  const load = await coldLoad(browser, baseURL!, 800_000)
  expect(load.bytes).toBeGreaterThan(MAX_BYTES)
})

test('the first paint comes in time, median of 5 cold loads', async ({ browser, baseURL }) => {
  const paints: number[] = []
  for (let i = 0; i < 5; i++) paints.push((await coldLoad(browser, baseURL!)).paint)
  const median = [...paints].sort((a, b) => a - b)[2]!
  console.log(`first paint: ${paints.map((p) => Math.round(p)).join(', ')} ms, median ${Math.round(median)}, limit ${MAX_PAINT_MS}`)
  expect(median).toBeLessThanOrEqual(MAX_PAINT_MS)
})

test('an unknown path answers 404 with one line and a link to the first page', async ({ page }) => {
  const answer = await page.goto('/no-such-page')
  expect(answer!.status()).toBe(404)
  const lines = (await page.locator('body').innerText()).split('\n').filter((line) => line.trim() !== '')
  expect(lines.length).toBe(1)
  await expect(page.locator('a[href="/"]')).toBeVisible()
})
