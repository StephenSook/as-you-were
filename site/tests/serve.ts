// Serves the built page to the tests of one worker. With BASE set, the tests go to that address.
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs'
import { createServer } from 'node:http'
import type { AddressInfo } from 'node:net'
import { extname, join, normalize } from 'node:path'
import { test as base, expect, type Page } from '@playwright/test'
import type { Run } from '../src/data/run.ts'
import { known } from './numbers.ts'

export const dist = join(import.meta.dirname, '..', 'dist')
// The page as it goes out, built from the recorded rounds. All other tests are on the sample.
export const recorded = join(import.meta.dirname, '..', 'dist-recorded')
// The same, built for a host that has it in a folder with the name of the repository, as GitHub Pages does.
export const inFolder = join(import.meta.dirname, '..', 'dist-folder')
export const folder = `/${(JSON.parse(readFileSync(join(import.meta.dirname, '..', 'package.json'), 'utf8')) as { repository: string }).repository.split('/').at(-1)!}/`

const types: Record<string, string> = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json',
  '.txt': 'text/plain; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.woff2': 'font/woff2',
  // Sent as it is. The host does not say that a browser has to unpack it.
  '.gz': 'application/gzip',
}

export const test = base.extend<{ run: (id: string) => Run }, { built: string; base: string; address: string }>({
  built: [dist, { scope: 'worker', option: true }],
  // The folder of the host in which the page lies.
  base: ['/', { scope: 'worker', option: true }],
  address: [
    async ({ built, base }, use) => {
      if (process.env.BASE) return use(process.env.BASE)
      const server = createServer((ask, answer) => {
        const asked = decodeURIComponent(new URL(ask.url ?? '/', 'http://x').pathname)
        if (!asked.startsWith(base)) {
          answer.writeHead(404, { 'content-type': 'text/plain' }).end('outside the folder')
          return
        }
        let file = join(built, normalize(asked.slice(base.length - 1)))
        if (existsSync(file) && statSync(file).isDirectory()) file = join(file, 'index.html')
        if (!file.startsWith(built) || !existsSync(file)) {
          // As the host does it: the built 404 page, with the status 404.
          const page = join(built, '404.html')
          const has = existsSync(page)
          answer.writeHead(404, { 'content-type': has ? types['.html'] : 'text/plain' }).end(has ? readFileSync(page) : 'not found')
          return
        }
        answer.writeHead(200, { 'content-type': types[extname(file)] ?? 'application/octet-stream' }).end(readFileSync(file))
      })
      await new Promise<void>((done) => server.listen(0, '127.0.0.1', done))
      await use(`http://127.0.0.1:${(server.address() as AddressInfo).port}${base.slice(0, -1)}`)
      // A browser can hold a connection on which it never asked anything. Node does not count that one as idle, and would wait for it for ever.
      await new Promise((done) => {
        server.close(done)
        server.closeAllConnections()
      })
    },
    { scope: 'worker' },
  ],
  // With a folder it ends in a slash, so that './evidence/' is a page in the folder.
  baseURL: async ({ address, base }, use) => use(base === '/' ? address : `${address}/`),
  // The run file as the page gets it, so that no test types a number of its own.
  run: async ({ built }, use) => use((id) => JSON.parse(readFileSync(join(built, 'data', `${id}.json`), 'utf8')) as Run),
})

export { expect }

// The count after the one pause of a run, and the count before it.
export function aroundPause(run: Run): { before: number; after: number } {
  const at = run.samples.findIndex(([t], i) => i > 0 && t - run.samples[i - 1]![0] === run.pause_ms)
  return { before: run.samples[at - 1]![1], after: run.samples[at]![1] }
}

export const shown = (count: number): string => count.toLocaleString('en-US')

// Waits until the page has come to rest: the ground has not moved for a while, and a slow browser has drawn some frames in it.
export const still = (page: Page) =>
  page.evaluate(async () => {
    const [sheet, world] = [document.querySelector<HTMLElement>('[data-tilt]')!, document.querySelector<HTMLElement>('.world')!]
    let [was, since, frames] = ['none yet', 0, 0]
    while (performance.now() - since < 250 || frames < 10) {
      const now = `${sheet.style.transform} ${world.style.translate}`
      if (now !== was) [was, since, frames] = [now, performance.now(), 0]
      await new Promise(requestAnimationFrame)
      frames++
    }
  })

// To the road by the arrow. On a screen that is lower than the stage the first scroll brings the arrow into view.
export async function down(page: Page): Promise<void> {
  const hidden = await page.locator('.stage').evaluate((stage) => Math.max(0, (stage as HTMLElement).offsetHeight - innerHeight))
  if (hidden > 0) {
    // After a taller window the mouse can stand outside of this one, and then Firefox does not scroll.
    await page.mouse.move(8, 8)
    await page.mouse.wheel(0, hidden)
    await still(page)
  }
  await page.locator('.down').click()
}

// The same for a page that was opened with openAt. It does not wait for real time, so it is much faster.
// The browser tells of a scroll in real time, so it counts only when the page has heard of the last one.
export async function rest(page: Page): Promise<void> {
  const place = () => page.locator('[data-tilt]').evaluate((sheet) => {
    const heard = (window as { heard?: number }).heard === scrollY
    return heard ? `${(sheet as HTMLElement).style.transform} ${sheet.closest<HTMLElement>('.world')!.style.translate} ${scrollY}` : ''
  })
  let was = ''
  for (let same = 0; same < 2; ) {
    await page.waitForTimeout(30)
    await page.clock.runFor(500)
    const now = await place()
    same = now !== '' && now === was ? same + 1 : 0
    was = now
  }
}

// Opens a page on a clock that only the test turns, with the entrance behind it.
// A link to a moment has pressed the button already, and there the slider says that the page is ready.
export async function openAt(page: Page, path: string, ready = '.crash'): Promise<void> {
  await page.addInitScript(() => {
    Object.assign(window, { heard: 0 })
    addEventListener('scroll', () => Object.assign(window, { heard: scrollY }))
  })
  await page.clock.install({ time: 0 })
  await page.goto(path)
  await expect(async () => {
    await page.clock.runFor(500)
    await expect(page.locator(`html[data-loader="done"] ${ready}`)).toBeEnabled({ timeout: 100 })
  }).toPass({ timeout: 15_000 })
  // Until now it also went on with the real time.
  await page.clock.pauseAt((await page.evaluate(() => Date.now())) + 2000)
}

// What a page may take its numbers from: the runs that it names, or every run when it names none, then the list of allowed numbers.
// A run brings the round of virtax alone with it.
export function sources(built: string, runs: string[], path: string) {
  const site = join(import.meta.dirname, '..')
  const data = join(built, 'data')
  const names = runs.length > 0 ? runs.map((id) => `${id}.json`) : readdirSync(data)
  const texts = names.map((n) => readFileSync(join(data, n), 'utf8'))
  // The evidence page quotes the page of limits as it is in the repository, and names the builds of the kernel on which machines are protected.
  // On no other page a number is right because the limits have it: they hold so many that one of them, the number of a report, was the same
  // as one that a test had planted.
  for (const file of [...(path.endsWith('/evidence/') ? ['docs/LIMITS.md'] : []), 'raise/state/src/kernels.rs']) texts.push(readFileSync(join(site, '..', file), 'utf8'))
  expect(texts.length).toBeGreaterThan(0)
  return known(texts, JSON.parse(readFileSync(join(site, 'tests', 'number-allow.json'), 'utf8')))
}

// The words on the page. Firefox joins the words of a drawing without a gap, and two numbers side by side become a third one,
// so those are read one by one.
export const said = (page: Page): Promise<string> =>
  page.locator('body').evaluate((body) => {
    const drawings = [...body.querySelectorAll<SVGElement>('svg')]
    const drawn = drawings.flatMap((svg) => [...svg.querySelectorAll('text')].map((el) => el.textContent))
    const were = drawings.map((svg) => svg.style.display)
    for (const svg of drawings) svg.style.display = 'none'
    const words = (body as HTMLElement).innerText
    drawings.forEach((svg, i) => (svg.style.display = were[i]!))
    return [words, ...drawn].join('\n')
  })

export const named = (page: Page) => page.locator('[data-run], [data-tally]').evaluateAll((all) => all.map((el) => (el as HTMLElement).dataset.run ?? (el as HTMLElement).dataset.tally!))

// Goes down the road and gives the longest way on which no word of it can be read, in screens, and where it begins.
export async function emptiest(page: Page, path: string, size: { width: number; height: number }): Promise<{ screens: number; from: number }> {
  await page.setViewportSize({ width: size.width, height: size.height - 200 })
  await page.goto(path)
  await page.waitForFunction(() => document.documentElement.classList.contains('space') && !document.documentElement.dataset.loader?.includes('play'))
  // The page follows the hand at once, so that it need not be waited for at each place. It hears of that with the new size.
  await page.addStyleTag({ content: ':root { --time-lag: 1ms !important }' })
  await page.setViewportSize(size)
  await still(page)
  return page.evaluate(async () => {
    const frames = async (n: number) => {
      for (let i = 0; i < n; i++) await new Promise(requestAnimationFrame)
    }
    const words = [...document.querySelectorAll<HTMLElement>('.road h2, .road h3, .road .silence, .road .events > li, .road .close p')]
    const rail = document.querySelector('.rail')!.getBoundingClientRect()
    const foot = rail.left < 1 ? rail.top : innerHeight
    const read = () => words.some((el) => {
      const { top, bottom } = el.getBoundingClientRect()
      return Number(getComputedStyle(el.closest('.silence') ?? el).opacity) >= 0.5 && Math.min(bottom, foot) - top >= Math.min(24, (bottom - top) * 0.7)
    })
    const readAt = async (y: number): Promise<boolean> => {
      scrollTo(0, y)
      await frames(3)
      return read()
    }
    let [longest, since, from] = [0, -1, 0]
    const note = (y: number, words: boolean): void => {
      if (words) since = -1
      else {
        if (since < 0) since = y
        if (y - since > longest) [longest, from] = [y - since, since]
      }
    }
    // The ground has come to its place after a little more than half a screen. From there on every 20 px count. A place between two
    // that are alike is left out: it could only hide a gap of less than 40 px, and to look at each of them takes twice as long.
    const [first, step] = [Math.ceil(innerHeight * 0.53), 20]
    const last = first + Math.floor((document.documentElement.scrollHeight - innerHeight - first) / step) * step
    let was = true
    for (let y = first; y <= last; y = y === last ? Infinity : Math.min(y + 2 * step, last)) {
      const words = await readAt(y)
      if (words !== was && y > first) note(y - step, await readAt(y - step))
      note(y, words)
      was = words
    }
    return { screens: longest / innerHeight, from }
  })
}

export type Clip = { x: number; y: number; width: number; height: number }

// What the window shows. A screenshot of WebKit is painted anew and without depth, unlike its screen: there a word lies beside the place
// that its box names, and what stands before what cannot be seen. A frame of the screencast is the screen itself, as a JPEG of its size.
export async function screen(page: Page): Promise<Buffer> {
  // What was changed just now has to be on it.
  await page.evaluate(() => new Promise((drawn) => requestAnimationFrame(() => requestAnimationFrame(drawn))))
  let shown: (frame: Buffer) => void
  const frame = new Promise<Buffer>((done) => (shown = done))
  await page.screencast.start({ size: page.viewportSize()!, quality: 100, onFrame: ({ data }) => shown(data) })
  const first = await frame
  await page.screencast.stop()
  return first
}

// How many dots of two pictures of the same size differ by more than the edge of a letter does when it is drawn anew. With a clip only those in it.
export const differs = (page: Page, one: Buffer, other: Buffer, clip?: Clip) =>
  page.evaluate(async ({ pictures, clip }) => {
    const [a, b] = await Promise.all(pictures.map(async (text) => {
      const picture = await createImageBitmap(await (await fetch(`data:image/png;base64,${text}`)).blob())
      const { x, y, width, height } = clip ?? { x: 0, y: 0, width: picture.width, height: picture.height }
      const pen = new OffscreenCanvas(Math.ceil(width), Math.ceil(height)).getContext('2d')!
      pen.drawImage(picture, -Math.floor(x), -Math.floor(y))
      return pen.getImageData(0, 0, Math.ceil(width), Math.ceil(height)).data
    }))
    let dots = 0
    for (let i = 0; i < a!.length; i += 4) if ([0, 1, 2].some((c) => Math.abs(a![i + c]! - b![i + c]!) > 16)) dots++
    return dots
  }, { pictures: [one, other].map((picture) => picture.toString('base64')), clip })
