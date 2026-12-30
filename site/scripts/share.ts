// Draws the pictures that a chat shows beside a link to the site. "npm run share" after "npm run build".
//   public/share.png        the first page at the end of its run, without what belongs to a visitor's hand, and with the count of the long
//                           series in the place of the answers. It speaks of a real server
//   public/share-count.png  for the page that counts a test on two virtual servers. It says what the page is for, and nothing of how it went
import { createServer } from 'node:http'
import { existsSync, readFileSync, statSync, writeFileSync } from 'node:fs'
import type { AddressInfo } from 'node:net'
import { extname, join } from 'node:path'
import { pathToFileURL } from 'node:url'
import { crc32 } from 'node:zlib'
import type { Long, Run } from '../src/data/run.ts'
import { headline, shown, wentOn } from '../src/stage/render.ts'

export const size = { width: 1200, height: 630 }
const site = join(import.meta.dirname, '..')

// All words of the picture, but for the name and the line of the console on the fallen server.
export function shareWords(run: Run & Long): [string, string, string] {
  const [, where, what] = wentOn(run)
  return [headline(run), `${shown(run.went_on.value)} of ${shown(run.of.value)}`, run.earlier ? `crashes ${where.replace(':', ',')} with an earlier build` : `crashes ${where} ${what}`]
}

export const shareAlt = (run: Run & Long): string => {
  const [head, count, what] = shareWords(run)
  return `${head} A server lies on the ground with the words of its panic. A second one stands behind it, and the same memory carries the words: ${count} ${what}.`
}

export const countWords = ['Count a test on virtual servers', 'in your own browser']
export const countAlt = `${countWords.join(' ')}. The drawing has two lines that run from a caller to two servers, and a crash at one of them.`

// The words stand in the file too, so that a test sees an old picture.
const KEY = 'Words'
function noted(png: Buffer, words: string[]): Buffer {
  const note = Buffer.from(`tEXt${KEY}\0${words.join('\n')}`, 'latin1')
  const [long, sum] = [Buffer.alloc(4), Buffer.alloc(4)]
  long.writeUInt32BE(note.length - 4)
  sum.writeUInt32BE(crc32(note))
  // Behind the head of the file, which always has the same length.
  return Buffer.concat([png.subarray(0, 33), long, note, sum, png.subarray(33)])
}
export function wordsIn(png: Buffer): string[] {
  for (let at = 8; at < png.length; at += png.readUInt32BE(at) + 12) {
    const [key, words] = png.subarray(at + 8, at + 8 + png.readUInt32BE(at)).toString('latin1').split('\0', 2)
    if (png.toString('latin1', at + 4, at + 8) === 'tEXt' && key === KEY) return words!.split('\n')
  }
  return []
}

const types: Record<string, string> = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.svg': 'image/svg+xml', '.woff2': 'font/woff2' }

// Room for the scene alone, and larger letters: a chat shows the picture a third as wide.
const look = `
:root { --u: 11.1px !important; --foot: 2px !important; --tape: 0px !important; --second: 0px !important; }
.stage > :is(.intro, .tape, .act, .label, .also, .down), .word, .recovery, .about a { display: none !important; }
.stage h1 { margin-top: 2px !important; font-size: 58px !important; }
.stage .name { top: auto !important; bottom: 88px; left: 36px !important; font-size: 26px !important; line-height: 30px; }
.stage .mark { height: 24px; }
.stage .about { top: auto !important; bottom: 34px; left: 36px !important; font: 600 17px/24px var(--type-text) !important; }
.beam .front { display: grid !important; place-items: center; color: var(--frost); font: 700 25px/1 var(--type-text); }
`

const countLook = `
.recount { max-width: none !important; padding: 0 !important; }
.recount > :not(header, .top), .recount nav { display: none !important; }
.recount .name { position: absolute; left: 72px; bottom: 64px; font-size: 40px !important; }
.recount .name svg { width: 46px !important; margin-right: 14px !important; }
.recount header { position: absolute; inset: 0; margin: 0 !important; }
.recount h1 { position: absolute; left: 72px; top: 64px; font-size: 88px !important; line-height: 0.98 !important; white-space: pre; }
.recount .wires { position: absolute; right: 60px; bottom: 48px; width: 640px !important; }
`

async function draw(dir: string): Promise<void> {
  const run = JSON.parse(readFileSync(join(dir, 'data', `${Object.keys(JSON.parse(readFileSync(join(site, 'rounds.json'), 'utf8')) as object)[0]!}.json`), 'utf8')) as Run & Long
  if (run.sample) throw new Error(`${dir} was built from sample data`)
  const words = shareWords(run)
  const server = createServer((ask, answer) => {
    let file = join(dir, decodeURIComponent(new URL(ask.url!, 'http://x').pathname))
    if (existsSync(file) && statSync(file).isDirectory()) file = join(file, 'index.html')
    if (!existsSync(file)) return void answer.writeHead(404).end()
    answer.writeHead(200, { 'content-type': types[extname(file)] ?? 'application/octet-stream' }).end(readFileSync(file))
  })
  await new Promise<void>((done) => server.listen(0, '127.0.0.1', done))
  const { chromium } = await import('@playwright/test')
  const browser = await chromium.launch()
  try {
    const page = await browser.newPage({ viewport: size, colorScheme: 'light' })
    const base = `http://127.0.0.1:${(server.address() as AddressInfo).port}/`
    await page.goto(`${base}#at=999999999`)
    await page.locator('.stage[data-played]').waitFor()
    await page.addStyleTag({ content: look })
    await page.evaluate(([, count, what]) => {
      const text = count!.replace(' of ', '/')
      const load = document.querySelector<HTMLElement>('.load')!
      load.style.setProperty('--digits', String(text.length))
      load.querySelector('.count')!.textContent = text
      for (const copy of load.querySelectorAll<HTMLElement>('.deep')) copy.dataset.n = text
      load.querySelector('.beam .front')!.append(what!)
    }, words)
    // The scene measures itself again when the window changes.
    await page.setViewportSize({ ...size, height: size.height + 1 })
    await page.setViewportSize(size)
    await page.evaluate(() => document.fonts.ready)
    await page.waitForTimeout(500)
    writeFileSync(join(site, 'public', 'share.png'), noted(await page.screenshot(), words))

    await page.goto(`${base}count/`)
    await page.addStyleTag({ content: countLook })
    await page.locator('h1').evaluate((h1, words) => (h1.textContent = words), countWords.join('\n'))
    await page.evaluate(() => document.fonts.ready)
    writeFileSync(join(site, 'public', 'share-count.png'), noted(await page.screenshot(), countWords))
  } finally {
    await browser.close()
    server.closeAllConnections()
    server.close()
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  await draw(join(site, process.argv[2] ?? 'dist'))
  console.log('public/share.png, public/share-count.png')
}
