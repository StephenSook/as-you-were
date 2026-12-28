// What somebody sees who gets a link to a page in a chat: a title, a sentence and one picture of our own stage.
import { existsSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { countWords, shareWords, wordsIn } from '../scripts/share.ts'
import type { Long, Run } from '../src/data/run.ts'
import { numbersIn } from './numbers.ts'
import { expect, folder, inFolder, recorded, test } from './serve.ts'

test.use({ built: inFolder, base: folder })
test.skip(!!process.env.BASE, 'BASE names one built page, and it lies where it lies')

const site = join(import.meta.dirname, '..')
const { homepage } = JSON.parse(readFileSync(join(site, 'package.json'), 'utf8')) as { homepage: string }
const picture = join(site, 'public', 'share.png')

test('every page names its picture, its title and its sentence for a link in a chat, with whole addresses', async ({ page, baseURL }) => {
  expect(new URL(homepage).pathname, 'the folder in which the host has the site').toBe(folder)
  const titles = new Set<string>()
  for (const path of ['', 'how/', 'evidence/', 'count/']) {
    await page.goto(`./${path}`)
    const said = Object.fromEntries(await page.locator('head > meta[property^="og:"], head > meta[name^="twitter:"]').evaluateAll((all) =>
      all.map((meta) => [meta.getAttribute('property') ?? meta.getAttribute('name')!, meta.getAttribute('content')!])))
    expect(said, path).toMatchObject({
      'og:type': 'website', 'og:site_name': 'As You Were', 'og:url': `${homepage}${path}`, 'og:image': `${homepage}${path === 'count/' ? 'share-count.png' : 'share.png'}`,
      'og:image:width': '1200', 'og:image:height': '630', 'twitter:card': 'summary_large_image',
      'og:description': await page.locator('head > meta[name="description"]').getAttribute('content'),
    })
    expect(said['og:title'], path).toContain('As You Were')
    for (const name of ['title', 'description', 'image', 'image:alt']) expect(said[`twitter:${name}`], path).toBe(said[`og:${name}`])
    expect(said['og:image:alt']!.length, path).toBeGreaterThan(40)
    titles.add(said['og:title']!)
    // The host has the picture there.
    const answer = await page.request.get(new URL(said['og:image']!.slice(homepage.length), baseURL!).href)
    expect([answer.status(), answer.headers()['content-type']], path).toEqual([200, 'image/png'])
  }
  expect(titles.size).toBe(4)
})

// The first page and the proof are about a real server. This page counts a test on two virtual ones, and a reader of a chat sees nothing
// but the title, the sentence and the picture.
test('what a chat shows of the page that counts speaks of its virtual servers, and of no real one', () => {
  for (const built of [inFolder, recorded]) {
    const head = readFileSync(join(built, 'count', 'index.html'), 'utf8').split('</head>')[0]!
    const said = Object.fromEntries([...head.matchAll(/<meta (?:property|name)="((?:og|twitter):[^"]+)" content="([^"]*)"/g)].map(([, name, content]) => [name!, content!]))
    for (const name of ['og:title', 'og:description', 'og:image:alt', 'twitter:title', 'twitter:description', 'twitter:image:alt']) {
      expect(said[name], `${name} is there`).toBeTruthy()
      expect(said[name], name).not.toMatch(/real server/i)
      expect(said[name], name).toMatch(/virtual server/i)
    }
    expect(said['twitter:image']).toBe(said['og:image'])
    // The words in the picture itself, and in its file no word of the other one.
    const words = wordsIn(readFileSync(join(built, said['og:image']!.slice(homepage.length)))).join(' ')
    expect(words).toMatch(/virtual server/i)
    expect(words).not.toMatch(/real server/i)
    expect(said['og:image:alt']).toContain(words)
    // It claims nothing: how it went is what the visitor's browser counts.
    expect(numbersIn(words)).toEqual([])
  }
})

test('the picture of the page that counts has its size and its words', () => {
  const file = readFileSync(join(site, 'public', 'share-count.png'))
  expect([file.readUInt32BE(16), file.readUInt32BE(20)]).toEqual([1200, 630])
  expect(file.length).toBeLessThan(300_000)
  expect(wordsIn(file), 'make it again: npm run share').toEqual(countWords)
})

test('the picture is one of the stage, of its size, and each word in it is what the page says today', async ({ page, run }) => {
  expect(existsSync(picture)).toBe(true)
  const file = readFileSync(picture)
  expect([file.readUInt32BE(16), file.readUInt32BE(20)]).toEqual([1200, 630])
  // A chat loads it for each reader.
  expect(file.length).toBeLessThan(300_000)
  const words = shareWords(run('real-hundred') as Run & Long)
  expect(wordsIn(file), 'make it again: npm run share').toEqual(words)
  // The alternative text says the same.
  await page.goto('./')
  const alt = (await page.locator('meta[property="og:image:alt"]').getAttribute('content'))!
  for (const one of words) expect(alt).toContain(one)
  // Every number in it is a counted one.
  const facts = JSON.parse(readFileSync(join(site, '..', 'results', 'facts.json'), 'utf8')) as Record<string, { value: number; n: number }>
  const { value, n } = facts['rented-4-went-on-after-100']!
  expect(numbersIn(words.join(' '))).toEqual([String(value), String(n)])
})
