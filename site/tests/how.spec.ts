// The page that says how it works: the drawing of the repository, and the crash of the first page step by step, with its times and its code.
import { execFileSync, spawnSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { code } from '../src/how/page.ts'
import { words } from '../src/stage/recovery.ts'
import { numbersIn, unknown } from './numbers.ts'
import { aroundPause, expect, recorded, said, shown, sources, test } from './serve.ts'

test.use({ built: recorded })
test.skip(!!process.env.BASE, 'BASE names one built page, and it is the other one')

const root = join(import.meta.dirname, '..', '..')
const files = new Map<string, string[]>()
const held = (href: string): string => {
  const [, commit, file, line] = /\/blob\/([0-9a-f]{40})\/([^#]+)#L(\d+)$/.exec(href)!
  const at = `${commit}:${file}`
  if (!files.has(at)) files.set(at, execFileSync('git', ['show', at], { cwd: root, encoding: 'utf8', maxBuffer: 1 << 28 }).split('\n'))
  return files.get(at)![Number(line) - 1]!
}

test('each step has its name, its time from the round, its bar on the scale of the silence, and the line of the raw file', async ({ page, run }) => {
  const data = run('real-hundred')
  const parts = data.recovery!
  const [from, to] = data.silences.find(([a, b]) => b - a === data.pause_ms)!
  await page.goto('/how/')
  await expect(page.locator('#steps h2')).toHaveText(`${shown(data.pause_ms)} ms, step by step`)
  const rows = page.locator('#steps .steps > li')
  await expect(rows).toHaveCount(parts.length)
  await expect(rows.locator('h3')).toHaveText(parts.map(({ step }) => words[step]))
  await expect(rows.locator('.ms')).toHaveText(parts.map(({ min_ms, max_ms }) => `${min_ms === max_ms ? min_ms : `${min_ms} to ${max_ms}`} ms`))
  // Every time but the first and the last is the way from one line of the server's own list to the next.
  let done = 0
  for (const [i, { step, min_ms }] of parts.entries()) {
    const raw = rows.nth(i).locator('.raw')
    if (step === 'stop' || step === 'answer') {
      await expect(raw).toHaveCount(0)
      continue
    }
    const line = held((await raw.getAttribute('href'))!)
    const ms = Number(/"after_ms":(\d+)|^ *(\d+) ms /.exec(line)!.slice(1).find(Boolean))
    expect(ms - done, `${step}: ${line.slice(0, 80)}`).toBe(min_ms)
    done = ms
  }
  expect(done).toBeGreaterThan(1000)
  // The bars follow one another from the one edge to the other.
  for (const [width, height] of [[1440, 900], [390, 844]] as const) {
    await page.setViewportSize({ width, height })
    const { left, right, bars } = await page.locator('#steps .steps').evaluate((list) => {
      const { left, right } = list.getBoundingClientRect()
      const bars = [...list.querySelectorAll('.bar')].map((bar) => (({ left, right }) => ({ left, right }))(bar.getBoundingClientRect()))
      return { left: left + list.clientLeft, right: right - list.clientLeft, bars }
    })
    const at = (ms: number): number => left + ((ms - from) / (to - from)) * (right - left)
    for (const [i, bar] of bars.entries()) {
      expect(Math.abs(bar.left - at(i === 0 ? from : parts[i - 1]!.end_ms)), `the begin of bar ${i + 1} at ${width}`).toBeLessThan(3)
      expect(Math.abs(bar.right - at(parts[i]!.end_ms)), `the end of bar ${i + 1} at ${width}`).toBeLessThan(3)
    }
  }
})

test('it begins with the line of the panic and ends with the next answer, each with its line', async ({ page, run }) => {
  const data = run('real-hundred')
  const { before, after } = aroundPause(data)
  await page.goto('/how/')
  const [crash, back] = [page.locator('.edge.crash'), page.locator('.edge.back')]
  const panic = data.events.find((e) => e.step === 'panic')!
  await expect(crash).toContainText(panic.text.replace(/\s+/g, ' '))
  expect(held((await crash.locator('a').first().getAttribute('href'))!)).toContain(panic.text)
  // The machine answered for a moment after the panic, and the page does not say that the answer came before it.
  expect(data.samples.find(([, n]) => n === before)![0]).toBeGreaterThan(panic.t_ms)
  await expect(crash).toContainText(`The machine still gives answer ${shown(before)}. Then the caller hears nothing.`)
  await expect(back).toHaveText(`Answer ${shown(after)} comes on the same connection, ${shown(data.pause_ms)} ms after the last one.`)
  for (const [part, count] of [[crash, before], [back, after]] as const) {
    const line = JSON.parse(held((await part.getByRole('link', { name: shown(count), exact: true }).getAttribute('href'))!)) as { count: number }
    expect(line.count).toBe(count)
  }
  // The same start of the machine and the same connection gave both.
  const starts = await Promise.all([[crash, before], [back, after]].map(async ([part, count]) =>
    (JSON.parse(held((await (part as typeof crash).getByRole('link', { name: shown(count as number), exact: true }).getAttribute('href'))!)) as { boot: string }).boot))
  expect(starts[0]).toMatch(/[0-9a-f-]{8,}/)
  expect(starts[1]).toBe(starts[0])
})

test('each function that it names begins in the line behind its link, and each page of the repository has the part', async ({ page }) => {
  await page.goto('/how/')
  let checked = 0
  for (const [step, all] of Object.entries(code)) {
    const links = page.locator(`#steps [data-step="${step}"] .ways a:not(.raw)`)
    if (all.length === 0) continue
    await expect(links).toHaveCount(all.length)
    for (const [i, { file, name, begins }] of all.entries()) {
      const link = links.nth(i)
      await expect(link).toHaveText(`${file.split('/').at(-1)} ${name}`)
      const href = (await link.getAttribute('href'))!
      expect(href).toContain(`/${file}#L`)
      expect(held(href).trim(), href).toMatch(new RegExp(`^${begins.replace(/[^\w ]/g, '\\$&')}`))
      expect(begins, name).toContain(name)
      checked += 1
    }
  }
  expect(checked).toBeGreaterThan(11)
  const pages = await page.locator('main a[href*="/docs/"]').evaluateAll((all) => all.map((a) => a.getAttribute('href')!))
  expect(pages.length).toBeGreaterThan(3)
  for (const href of pages) {
    const [, commit, file, part] = /\/blob\/([0-9a-f]{40})\/([^#]+)(?:#(.+))?$/.exec(href)!
    const text = spawnSync('git', ['show', `${commit}:${file}`], { cwd: root, encoding: 'utf8' }).stdout
    const heads = [...text.matchAll(/^#+ (.*)$/gm)].map(([, head]) => head!.toLowerCase().replace(/[^\w -]/g, '').replaceAll(' ', '-'))
    if (part) expect(heads, href).toContain(part)
    else expect(text.length, href).toBeGreaterThan(100)
  }
  // The same functions stand in the steps of docs/DESIGN.md, or in its hard parts.
  const design = readFileSync(join(root, 'docs', 'DESIGN.md'), 'utf8')
  const known = Object.values(code).flat().filter(({ file, name }) => design.includes(`${file}::${name}`))
  expect(known.length).toBeGreaterThan(8)
})

test('the drawing is the one of the repository, a phone gets the narrow one, and nothing is wider than the screen', async ({ page }) => {
  await page.goto('/how/')
  const drawing = page.locator('.drawn img')
  const text = (name: string): string => readFileSync(join(root, 'docs', 'pictures', name), 'utf8')
  await expect(drawing).toHaveAttribute('alt', /<desc id="alt">([^<]+)</.exec(text('how.svg'))![1]!)
  for (const [width, name] of [[1920, 'how.svg'], [1440, 'how.svg'], [1024, 'how.svg'], [768, 'how.svg'], [640, 'how-narrow.svg'], [390, 'how-narrow.svg'], [320, 'how-narrow.svg']] as const) {
    await page.setViewportSize({ width, height: 844 })
    await expect.poll(() => drawing.evaluate((img: HTMLImageElement) => img.currentSrc), { message: String(width) }).toMatch(new RegExp(`/pictures/${name.replace('.', '\\.')}$`))
    expect.soft(await page.evaluate(() => document.documentElement.scrollWidth), `at ${width}`).toBeLessThanOrEqual(width)
    // The words of the drawing begin where those of the page do.
    const { edge, own, high, wide } = await drawing.evaluate((img: HTMLImageElement) => {
      const box = img.getBoundingClientRect()
      return { edge: box.left + box.width * (img.currentSrc.includes('narrow') ? 36 / 720 : 64 / 1600), own: document.querySelector('.lead')!.getBoundingClientRect().left, high: box.height, wide: box.width }
    })
    expect.soft(Math.abs(edge - own), `the edge at ${width}`).toBeLessThan(4)
    // Not pressed out of its shape.
    expect.soft(high / wide, `the shape at ${width}`).toBeCloseTo(name === 'how.svg' ? 1000 / 1600 : Number(/viewBox="0 0 720 (\d+)"/.exec(text(name))![1]) / 720, 1)
  }
  expect(await (await page.request.get('/pictures/how-narrow.svg')).text()).toBe(text('how-narrow.svg'))
})

test('every number on it is one of the round or of a link to a line', async ({ page }) => {
  await page.goto('/how/')
  // The number of a line stands in the name of its link.
  const lines = (await page.locator('.raw').allTextContents()).map((text) => /:(\d+)$/.exec(text)![1]!)
  const text = (await said(page)).replace(/kept\.txt:\d+/g, '')
  expect(lines).toHaveLength(6)
  expect(numbersIn(text).length).toBeGreaterThan(12)
  expect(unknown(text, sources(recorded, ['real-hundred'], '/how/'))).toEqual([])
})

test('the other pages lead to it, and without scripts it is the same', async ({ page, browser, baseURL }) => {
  for (const [path, part] of [['/', '.about'], ['/', '.close'], ['/evidence/', 'nav'], ['/count/', 'nav']] as const) {
    await page.goto(path)
    const link = page.locator(part).getByRole('link', { name: /^how it works$/i, includeHidden: true })
    await expect(link, `${path} ${part}`).toHaveCount(1)
    expect(new URL((await link.getAttribute('href'))!, page.url()).pathname).toBe('/how/')
  }
  await page.goto('/how/')
  const context = await browser.newContext({ baseURL, javaScriptEnabled: false })
  const plain = await context.newPage()
  await plain.goto('/how/')
  expect(await said(plain)).toBe(await said(page))
  await context.close()
})

test('the made-up sample has no steps of a server, and the page does not show any', async ({ browser }) => {
  const html = readFileSync(join(import.meta.dirname, '..', 'dist', 'how', 'index.html'), 'utf8')
  expect(html).toContain('Sample data. Not a run.')
  expect(html).not.toContain('id="steps"')
  expect(browser.isConnected()).toBe(true)
})
