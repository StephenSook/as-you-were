import { readdirSync } from 'node:fs'
import { join } from 'node:path'
import { numbersIn, unknown } from './numbers.ts'
import { dist, expect, named, said, sources, test } from './serve.ts'

function pages(dir: string, under = ''): string[] {
  return readdirSync(join(dir, under), { withFileTypes: true }).flatMap((entry) => {
    const path = `${under}/${entry.name}`
    if (entry.isDirectory()) return pages(dir, path)
    return entry.name.endsWith('.html') ? [path.replace(/index\.html$/, '')] : []
  })
}

test('every number on every page comes from a run file, with and without scripts', async ({ page, browser, baseURL }) => {
  // The page that counts has numbers of another source. tests/count.spec.ts looks at them.
  const paths = pages(dist).filter((path) => path !== '/count/')
  expect(paths.length).toBeGreaterThan(0)
  const plain = await browser.newContext({ javaScriptEnabled: false, baseURL })
  let checked = 0
  for (const path of paths) {
    const texts: string[] = []
    const still = await plain.newPage()
    await still.goto(path)
    const from = sources(dist, await named(still))
    texts.push(await said(still))
    await page.goto(path)
    texts.push(await said(page))
    const crash = page.locator('.crash')
    if ((await crash.count()) > 0) {
      await crash.click()
      await page.waitForTimeout(700)
      texts.push(await said(page))
      await expect(page.locator('.after')).toBeVisible({ timeout: 15_000 })
      texts.push(await said(page))
    }
    for (const text of texts) {
      expect(unknown(text, from), `numbers on ${path} that no run file holds`).toEqual([])
      checked += numbersIn(text).length
    }
  }
  await plain.close()
  console.log(`numbers checked: ${checked} on ${paths.length} page(s)`)
  expect(checked).toBeGreaterThan(0)
})

test('one changed digit in the built page is found', async ({ browser, baseURL }) => {
  const plain = await browser.newContext({ javaScriptEnabled: false, baseURL })
  const page = await plain.newPage()
  let to = 0
  let was = ''
  await page.route('**/*', async (route) => {
    const answer = await route.fetch()
    if (!answer.headers()['content-type']?.includes('text/html')) return route.fulfill({ response: answer })
    // The first digit of the count becomes another digit.
    const planted = (await answer.text()).replace(/(<p class="count"[^>]*>)(\d)/, (_, tag: string, digit: string) => {
      was = digit
      return `${tag}${to}`
    })
    await route.fulfill({ response: answer, body: planted })
  })
  const found: number[] = []
  for (to = 0; to <= 9; to++) {
    await page.goto('/')
    const strange = unknown(await said(page), sources(dist, await named(page)))
    if (String(to) === was) expect(strange).toEqual([])
    else if (strange.length === 1) found.push(to)
  }
  expect(was).not.toBe('')
  expect(found.length).toBe(9)
  await plain.close()
})
