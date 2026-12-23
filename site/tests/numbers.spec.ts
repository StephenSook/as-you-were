import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import type { Page } from '@playwright/test'
import { known, numbersIn, unknown } from './numbers.ts'
import { dist, expect, test } from './serve.ts'

const site = join(import.meta.dirname, '..')

function pages(dir: string, under = ''): string[] {
  return readdirSync(join(dir, under), { withFileTypes: true }).flatMap((entry) => {
    const path = `${under}/${entry.name}`
    if (entry.isDirectory()) return pages(dir, path)
    return entry.name.endsWith('.html') ? [path.replace(/index\.html$/, '')] : []
  })
}

// What a page may take its numbers from: the runs that it names, or every run when it names none,
// then the facts file and the list of allowed numbers.
function sources(runs: string[], controls = false) {
  const data = join(dist, 'data')
  const all = readdirSync(data).filter((n) => n.endsWith('.json') && n !== 'facts.json' && n !== 'controls.json')
  const names = runs.length > 0 ? runs.map((id) => `${id}.json`) : all
  const texts = names.map((n) => readFileSync(join(data, n), 'utf8'))
  texts.push(readFileSync(join(data, 'facts.json'), 'utf8'))
  if (controls) texts.push(readFileSync(join(data, 'controls.json'), 'utf8'))
  // The evidence page quotes the page of limits as it is in the repository.
  texts.push(readFileSync(join(site, '..', 'docs', 'LIMITS.md'), 'utf8'))
  expect(texts.length).toBeGreaterThan(0)
  return known(texts, JSON.parse(readFileSync(join(site, 'tests', 'number-allow.json'), 'utf8')))
}

// The words on the page. Firefox joins the words of a drawing without a gap, and two numbers side by side become a third one,
// so those are read one by one.
const said = (page: Page): Promise<string> =>
  page.locator('body').evaluate((body) => {
    const drawings = [...body.querySelectorAll<SVGElement>('svg')]
    const drawn = drawings.flatMap((svg) => [...svg.querySelectorAll('text')].map((el) => el.textContent))
    const were = drawings.map((svg) => svg.style.display)
    for (const svg of drawings) svg.style.display = 'none'
    const words = (body as HTMLElement).innerText
    drawings.forEach((svg, i) => (svg.style.display = were[i]!))
    return [words, ...drawn].join('\n')
  })

const named = (page: Page) => page.locator('[data-run]').evaluateAll((all) => all.map((el) => (el as HTMLElement).dataset.run!))

test('every number on every page comes from a run file, with and without scripts', async ({ page, browser, baseURL }) => {
  const paths = pages(dist)
  expect(paths.length).toBeGreaterThan(0)
  const plain = await browser.newContext({ javaScriptEnabled: false, baseURL })
  let checked = 0
  for (const path of paths) {
    const texts: string[] = []
    const still = await plain.newPage()
    await still.goto(path)
    // Only a page that shows a control may take its numbers.
    const from = sources(await named(still), (await still.locator('[data-control]').count()) > 0)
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
    const strange = unknown(await said(page), sources(await named(page)))
    if (String(to) === was) expect(strange).toEqual([])
    else if (strange.length === 1) found.push(to)
  }
  expect(was).not.toBe('')
  expect(found.length).toBe(9)
  await plain.close()
})
