// The page as it goes out, built from the recorded rounds of this repository.
import type { Page } from '@playwright/test'
import { execFileSync, spawnSync } from 'node:child_process'
import { readFileSync, statSync } from 'node:fs'
import { join, posix } from 'node:path'
import type { Session, Tally, Watched } from '../src/data/run.ts'
import { buildIn, releaseIn } from '../src/data/release.ts'
import { dayOf, span } from '../src/stage/render.ts'
import { aroundPause, type Clip, differs, emptiest, expect, named, openAt, recorded, rest, said, screen, shown, sources, still, test } from './serve.ts'
import { numbersIn, unknown } from './numbers.ts'
import { panicStays } from './panic.ts'

test.use({ built: recorded })
test.skip(!!process.env.BASE, 'BASE names one built page, and it is the other one')

const site = join(import.meta.dirname, '..')
const ids = ['real-hundred', 'three', 'real', 'one'] as const
const screens = [[1440, 900], [1366, 768], [1280, 720], [1152, 720], [1024, 768], [900, 700], [768, 1024], [700, 500], [640, 900], [414, 896], [390, 844], [375, 667], [360, 740], [320, 568]] as const
const sizes = [{ width: 1440, height: 900 }, { width: 390, height: 844 }]

test('nothing in it is a sample, so it may go out', async ({ page }) => {
  const check = spawnSync(process.execPath, [join(site, 'scripts', 'publish-check.ts'), recorded], { encoding: 'utf8' })
  expect(check).toMatchObject({ status: 0, stderr: '', stdout: expect.stringContaining('4 run file(s)') })
  for (const path of ['/', '/?run=three', '/?run=real', '/?run=one', '/how/', '/evidence/', '/count/']) {
    await page.goto(path)
    await expect(page.locator('h1')).toBeVisible()
    await expect(page.locator('.sample-flag')).toHaveCount(0)
    expect(await said(page)).not.toMatch(/sample|made-up/i)
  }
})

for (const id of ids)
  for (const size of sizes)
    test(`${id} at ${size.width} x ${size.height}: it says what ran and which round it shows, plays it, and its result is no time`, async ({ page, run }) => {
      const data = run(id)
      await page.setViewportSize(size)
      await page.goto(`/?run=${id}`)
      await expect(page.locator(`.stage[data-run="${id}"] .crash`)).toBeEnabled()
      const label = page.locator('.label')
      // None of them is of the build that is handed in, and each says so.
      const own = `an earlier build, ${buildIn(data)}`
      await expect(label).toHaveText(new RegExp(`^Recorded run, \\d+ December 2026, ${data.servers} ${data.real ? 'real' : 'virtual'} servers? on AMD\\. I crashed (it|them) on purpose\\. ${id === 'three' ? `A fourth, with the shared storage, stays up\\. virtax alone ran on ${dayOf(data.plain)}, on another computer\\. ` : data.real ? `${dayOf(data.plain) === dayOf(data) ? '' : `virtax alone ran on ${dayOf(data.plain)}\\. `}The caller, another server in the same data centre, measured both: my change and virtax alone\\. ` : ''}Shown: ${id === 'three' ? '' : 'the '}first counted run of ${own}${id === 'three' ? ', machine 1, on Server 2' : ''}\\.$`))
      // On a phone the line has less room. What stays up is never left out, and nothing is for one server.
      const seen = await label.innerText()
      expect(/ A fourth,? .*stays up\./.test(seen)).toBe(id === 'three')
      expect(seen.includes('1 real server')).toBe(data.real)
      expect(seen).toMatch(/^Recorded( run,)? 2\d December( 2026)?, \d (real|virtual) servers?/)
      expect(seen).toContain(`irst counted run of ${own}`)
      expect(seen.includes('The caller, another server')).toBe(data.real)
      expect(seen.includes(' measured both')).toBe(data.real)
      expect(seen.includes(' on purpose')).toBe(id === 'one' || size.width > 640)
      // A phone has no room for where virtax alone ran. The page of proof says it.
      expect(seen.includes(' another computer')).toBe(id === 'three' && size.width > 640)
      const { before, after } = aroundPause(data)
      const beam = page.locator('.count')
      await expect(beam).toHaveText(shown(span(data).standing))
      await beam.evaluate((el) => {
        const counts: [number, string][] = [[performance.now(), el.textContent!]]
        Object.assign(window, { counts })
        new MutationObserver(() => counts.push([performance.now(), el.textContent!])).observe(el, { childList: true, characterData: true, subtree: true })
      })
      // What the number is stands above the button until the servers fall there. Then the button says what the caller waits for.
      const intro = page.locator('.intro')
      await expect(intro).toHaveText(`The number: answers of ${id === 'three' ? 'one virtual machine' : `one of its ${data.real ? 'three' : data.on_server!.value} machines`}, counted by a caller. If ${id === 'three' ? "a server's" : 'its'} Linux panics, a second Linux in ${id === 'three' ? 'that' : 'the'} server takes over. ${id === 'three' ? 'Its' : 'The'} machines keep their memory.`)
      const button = page.locator('.crash')
      // What it plays stands on the button, before the press and until the end.
      const small = 'Recorded, at real speed'
      await expect(button).toHaveText(`Crash ${id === 'three' ? 'all three' : 'it'} ${small}`)
      const fits = () => button.evaluate((el) => {
        const words = document.createRange()
        words.selectNodeContents(el)
        const [slab, held] = [el, words].map((one) => one.getBoundingClientRect())
        // Both of its lines have room, and the slab has not grown for them.
        return slab!.height <= 64 && held!.top >= slab!.top && held!.bottom <= slab!.bottom - 4 && held!.left >= slab!.left + 8 && held!.right <= slab!.right - 8
      })
      expect(await fits(), 'the words lie on the slab').toBe(true)
      await button.click()
      await expect(intro).toBeHidden()
      await expect(button).toHaveText(`Waiting for answer ${shown(after)} ${small}`, { timeout: 1000 })
      expect(await fits(), 'the words of the wait lie on the slab').toBe(true)
      const came = `answer ${shown(after)} after ${shown(data.pause_ms)} ms`
      await expect(button).toHaveText(new RegExp(`^${came} ${small}$`, 'i'), { timeout: 10_000 })
      const result = page.locator('.after')
      await expect(result).toBeVisible({ timeout: 15_000 })
      expect(await label.innerText()).toMatch(new RegExp(`First counted run of ${own}${id === 'three' ? ', machine 1, on Server 2' : ''}: ${came}\\.$`))
      // The answers come every few ms after the crash, so not each of them has a frame of its own.
      const counts = (await page.evaluate(() => (window as unknown as { counts: [number, string][] }).counts)).map(([t, n]) => ({ t, n: Number(n.replaceAll(',', '')) }))
      const next = counts.findIndex(({ n }) => n > before)
      expect(counts[next]!.n).toBeGreaterThanOrEqual(after)
      expect(counts[next]!.n).toBeLessThan(after + 20)
      // The number before the silence can come some frames late when the computer is busy.
      expect(counts[next]!.t - counts[next - 1]!.t).toBeGreaterThanOrEqual(data.pause_ms - 300)
      expect(counts.map(({ n }) => n)).toEqual(counts.map(({ n }) => n).sort((a, b) => a - b))
      for (const words of [page.locator('h1'), result]) await expect(words).not.toContainText(/\d\s*(ms|s|seconds?|minutes?)\b/)
      await expect(result).toContainText(id === 'three' ? `${data.went_on.value} of ${data.of.value} machines went on, in ${data.rounds.value} runs.` : `An earlier build: ${data.went_on.value} of ${data.of.value} went on.`)
      await expect(result).toContainText(`virtax v0.1.19 alone: ${data.plain.went_on.value} of ${data.plain.of.value}.`)

      // The result, the servers over it, the line under it and the way down keep clear of one another. All in one frame: the screen shakes when a server falls.
      const { slab, line, down, fallen } = await page.evaluate(() => {
        const box = (el: Element | Range) => {
          const { left, right, top, bottom } = el.getBoundingClientRect()
          return { left, right, top, bottom }
        }
        const words = document.createRange()
        words.selectNodeContents(document.querySelector('.label')!)
        return { slab: box(document.querySelector('.after')!), line: box(words), down: box(document.querySelector('.down')!), fallen: Math.max(...[...document.querySelectorAll('.first .top')].map((el) => box(el).bottom)) }
      })
      expect(slab.left).toBeGreaterThanOrEqual(0)
      expect(slab.right).toBeLessThanOrEqual(size.width)
      expect(slab.bottom).toBeLessThanOrEqual(line.top)
      // The fallen one still lies there, and its edge may touch the slab.
      expect(fallen - slab.top).toBeLessThanOrEqual(6)
      expect(line.bottom).toBeLessThanOrEqual(size.height)
      expect(line.right).toBeLessThanOrEqual(down.left)

      // The replay goes on behind the result, to its last answer.
      await expect(page.locator('.stage')).toHaveAttribute('data-played', '', { timeout: 20_000 })
      // The end of the road holds the same result, below the servers, and the same number.
      await expect(beam).toHaveText(shown(data.samples.at(-1)![1]))
      await page.evaluate(() => scrollTo(0, document.documentElement.scrollHeight))
      await still(page)
      await expect(beam).toHaveText(shown(data.samples.at(-1)![1]))
      const feet = await page.locator('.server > .bar').first().evaluate((el) => el.getBoundingClientRect().bottom)
      for (const part of await page.locator('.close > *, .close a').all()) {
        const box = (await part.boundingBox())!
        expect(box.x).toBeGreaterThanOrEqual(0)
        expect(box.x + box.width).toBeLessThanOrEqual(size.width)
        expect(box.y).toBeGreaterThan(feet)
        expect(box.y + box.height).toBeLessThanOrEqual(size.height)
      }
    })

// What stands in front of the servers fades, and the first rows are the tallest ones.
for (const [id, width, height] of [['three', 1440, 900], ['three', 1280, 720], ['three', 1024, 768], ['three', 768, 1024], ['three', 390, 844], ['real', 1280, 720], ['one', 1024, 768]] as const)
  test(`${id} at ${width} x ${height}: a row of the road can be read while its link has the focus`, async ({ page, run }) => {
    test.slow()
    await page.setViewportSize({ width, height })
    await openAt(page, `/?run=${id}`)
    await page.locator('.down').focus()
    await page.keyboard.press('Enter')
    await rest(page)
    const files = page.locator('.road .events a')
    for (let i = 0; i < run(id).events.length; i++) {
      do await page.keyboard.press('Tab')
      while (await page.evaluate(() => !document.activeElement!.matches('.road .events a')))
      await rest(page)
      await expect(files.nth(i)).toBeFocused()
      const { shows, parts, feet } = await files.nth(i).evaluate((link) => {
        const row = link.closest('li')!
        return {
          shows: Number(getComputedStyle(row).opacity),
          parts: [...row.children].map((el) => ({ text: el.textContent, ...(({ top, bottom }) => ({ top, bottom }))(el.getBoundingClientRect()) })),
          feet: document.querySelector('.server > .bar')!.getBoundingClientRect().bottom,
        }
      })
      expect.soft(shows, `row ${i + 1}`).toBe(1)
      for (const { text, top, bottom } of parts) {
        expect.soft(top, `row ${i + 1}: ${text}`).toBeGreaterThan(feet)
        expect.soft(bottom, `row ${i + 1}: ${text}`).toBeLessThanOrEqual(height)
      }
    }
  })

for (const path of ['/', '/?run=three']) test(`${path}: the line at the foot keeps clear of the button, of the result, of the way down and of the edge on every screen`, async ({ page }) => {
  await page.goto(path)
  await expect(page.locator('.crash')).toBeEnabled()
  for (const over of ['.crash', '.after']) {
    if (over === '.after') {
      await page.locator('.crash').click()
      await expect(page.locator('.after')).toBeVisible({ timeout: 15_000 })
    }
    for (const [width, height] of screens) {
      await page.setViewportSize({ width, height })
      const { line, above, down, end } = await page.evaluate((over) => {
        const words = document.createRange()
        words.selectNodeContents(document.querySelector('.label')!)
        const [line, above, down, stage] = [words, ...[over, '.down', '.stage'].map((name) => document.querySelector(name)!)].map((el) => el.getBoundingClientRect())
        return { line: line!, above: above!, down: down!, end: stage!.bottom }
      }, over)
      expect.soft(line.top, `${over} at ${width}`).toBeGreaterThanOrEqual(above.bottom)
      expect.soft(Math.min(above.left, width - above.right), `${over}, the edges at ${width}`).toBeGreaterThanOrEqual(8)
      expect.soft(line.right, `the way down at ${width}`).toBeLessThanOrEqual(down.left)
      expect.soft(above.right <= down.left || above.bottom <= down.top, `the way down beside ${over} at ${width}`).toBe(true)
      expect.soft(line.left, `the edge at ${width}`).toBeGreaterThanOrEqual(8)
      expect.soft(line.bottom, `the end at ${width}`).toBeLessThanOrEqual(end)
    }
    await page.setViewportSize({ width: 1440, height: 900 })
  }
})

// The band of the sample takes height from the servers, so the lowest screens are looked at here, on the page that people see.
for (const path of ['/', '/?run=three', '/?run=real', '/?run=one'])
  test(`${path}: a phone on its side has the button on its first screen, clear of the servers and of the words under it`, async ({ page }) => {
    for (const [width, height] of [[932, 430], [844, 390], [740, 412], [667, 375]] as const) {
      await page.setViewportSize({ width, height })
      await page.goto(path)
      await expect(page.locator('html[data-loader="done"] .crash')).toBeEnabled({ timeout: 10_000 })
      const at = `${path} at ${width} x ${height}`
      const box = async (what: string) => (await page.locator(what).boundingBox())!
      const [button, intro, label] = [await box('.crash'), await box('.intro'), await box('.label')]
      const other = await box('.other a:visible')
      const feet = await page.locator('.server .second .front').evaluateAll((all) => Math.max(...all.map((el) => el.getBoundingClientRect().bottom)))
      expect.soft((await box('.stage .number')).y, `the number, ${at}`).toBeGreaterThanOrEqual((await box('h1')).y + (await box('h1')).height - 4)
      expect.soft(button.y, at).toBeGreaterThanOrEqual(feet)
      // On the lowest one its foot is cut off, and its words are there.
      expect.soft(button.y + button.height * (height < 390 ? 0.8 : 1), at).toBeLessThanOrEqual(height)
      expect.soft(other.y, at).toBeGreaterThanOrEqual(button.y + button.height)
      expect.soft(intro.y, at).toBeGreaterThanOrEqual(other.y + 20)
      expect.soft(intro.y + intro.height, at).toBeLessThanOrEqual(label.y + 1)
      await page.locator('.crash').click()
      await expect(page.locator('.intro')).toBeHidden()
    }
  })

// Looked at as pixels: a word can be in the page, in its place and visible, and still lie behind the beam that carries it.
for (const [path, servers] of [['/', 1], ['/?run=three', 3]] as const)
  test(`${path}: what each server says is painted before the beam`, async ({ page, browserName }) => {
    for (const [width, height] of [[1440, 900], [390, 844], [360, 740], [320, 568]] as const) {
      await page.setViewportSize({ width, height })
      await page.goto(path)
      await expect(page.locator('html[data-loader="done"] .crash')).toBeEnabled({ timeout: 10_000 })
      const words = page.locator('.does')
      await expect(words).toHaveCount(servers)
      for (const word of await words.all()) {
        const box = (await word.boundingBox())!
        // WebKit has no depth in a screenshot, so there the screen itself is looked at.
        const look = (): Promise<Buffer> => browserName === 'webkit' ? screen(page) : page.screenshot({ clip: box })
        const same = async (one: Buffer, other: Buffer) => browserName === 'webkit' ? (await differs(page, one, other, box)) === 0 : one.equals(other)
        const at = `${path} at ${width} x ${height}`
        const seen = await look()
        await word.evaluate((node) => (node.style.visibility = 'hidden'))
        const bare = await look()
        expect(await same(bare, await look()), `${at}: the beam alone looks the same twice`).toBe(true)
        expect(await same(seen, bare), `${at}: the word is painted`).toBe(false)
      }
    }
  })

test('the words of the panic stay on their server on the lowest screens too', async ({ page }) => {
  test.slow()
  await panicStays(page, ['/', '/?run=one', '/?run=three'], [[1440, 900], [844, 390], [667, 375], [390, 844], [375, 667], [360, 740], [360, 640], [320, 568]])
})

test('what the number is can be read between the servers and the button on every screen', async ({ page }) => {
  for (const path of ['/', '/?run=three']) {
    await page.goto(path)
    await expect(page.locator('html[data-loader="done"] .crash')).toBeEnabled({ timeout: 10_000 })
    // The last ones are phones on their side, where the servers stand low.
    for (const [width, height] of [...screens, [844, 390], [715, 560], [667, 375], [360, 640]] as const) {
      await page.setViewportSize({ width, height })
      const { words, rows, feet, button, foot, size } = await page.evaluate(() => {
        const text = document.createRange()
        text.selectNodeContents(document.querySelector('.intro')!)
        return {
          words: text.getBoundingClientRect(),
          rows: Math.round(text.getBoundingClientRect().height / parseFloat(getComputedStyle(document.querySelector('.intro')!).lineHeight)),
          feet: Math.max(...[...document.querySelectorAll('.server .second .front')].map((el) => el.getBoundingClientRect().bottom)),
          button: document.querySelector('.crash')!.getBoundingClientRect().top,
          foot: document.querySelector('.crash')!.getBoundingClientRect().bottom,
          size: parseFloat(getComputedStyle(document.querySelector('.intro')!).fontSize),
        }
      })
      const at = `${path} at ${width} x ${height}`
      expect.soft(words.height, at).toBeGreaterThan(10)
      expect.soft(rows, `the lines, ${at}`).toBeLessThanOrEqual(4)
      expect.soft(words.top, `the servers, ${at}`).toBeGreaterThanOrEqual(feet)
      // On the lowest phones on their side the two have changed places.
      if (width > height && height < 400) expect.soft(words.top, `the button, ${at}`).toBeGreaterThanOrEqual(foot)
      else expect.soft(words.bottom, `the button, ${at}`).toBeLessThanOrEqual(button)
      expect.soft(words.left, `the edge, ${at}`).toBeGreaterThanOrEqual(8)
      expect.soft(words.right, `the edge, ${at}`).toBeLessThanOrEqual(width - 8)
      expect.soft(size, at).toBeGreaterThanOrEqual(14)
    }
  }
})

test('the evidence says at the head of three servers that a fourth one stays up, and links to where that is written', async ({ page, run }) => {
  await page.goto('/evidence/')
  const { path, line, kept } = run('three').storage!
  const fourth = page.locator('#three > p').first().locator('a', { hasText: /^A fourth, with the shared storage, stays up\.$/ })
  await expect(fourth).toBeVisible()
  await expect(fourth).toHaveAttribute('href', new RegExp(`/blob/${kept}/${path}#L${line}$`))
  await expect(page.locator('#one', { hasText: 'A fourth' })).toHaveCount(0)
})

test('the table has a pair of rows for each series, and the one of three has no film', async ({ page }) => {
  await page.goto('/evidence/')
  await expect(page.locator('table.counts tr[data-tally] th')).toHaveText([
    // The rows of one build stand together. A crash that was played with two builds has virtax alone beside one of them.
    'One real server crashes under four loads, with my change',
    'One real server crashes, with my change',
    'Three virtual servers crash together, with my change', 'The same on virtax v0.1.19 alone',
    'One of three virtual servers crashes, with my change',
    'One real server crashes, with my change', 'The same on virtax v0.1.19 alone',
    'One virtual server crashes, with my change', 'The same on virtax v0.1.19 alone',
    'One of three virtual servers crashes, with my change', 'The same on virtax v0.1.19 alone',
    'Three virtual servers crash together, with my change',
    'One virtual server crashes on a public computer of GitHub, with my change', 'The same on virtax v0.1.21 alone',
  ])
  await expect(page.locator('main section[id] h2')).toHaveText(['The build that I hand in', '100 crashes of one real server', 'A transaction, open while the server panics', 'A small Kubernetes in the machines', 'The first of the 100 crashes', 'Three virtual servers crash together', 'One real server crashes', 'One virtual server crashes'])
})

test('the proof says whose the longest wait on the real server was, and what the caller of virtax alone met there', async ({ page, run }) => {
  const { longest } = run('real-later') as unknown as Tally
  const { longest: before, third, folder } = run('real')
  const { anew } = run('real').plain
  await page.goto('/evidence/')
  await expect(page.locator('tr[data-tally="real-later"] [data-head="Longest wait of a caller"] a')).toHaveAttribute('href', new RegExp(`/blob/${longest!.kept}/${longest!.path}#L${longest!.line}$`))
  await expect(page.locator('main p', { hasText: 'a second caller' })).toHaveText(`In the short series on the real server the longest wait was the one of a second caller, who asked the third machine: ${longest!.text} in round ${longest!.round}, and ${before.text} in round ${before.round}. That machine is not counted.`)
  // The chart shows the first of those rounds, and what that caller waited in it stands beside it.
  expect(third!.round).toBe(folder.split('/').at(-1))
  // On virtax alone the same three machines ran, and the same programs judged one of them. The older rounds are of another program.
  await expect(page.locator('#real > p', { hasText: 'programs that judge' })).toContainText(`In this round the caller of the third machine waited ${third!.text}. The same programs judged one machine of virtax alone.`)
  await expect(page.locator('#one > p', { hasText: 'programs that judge' })).toContainText('virtax alone had one machine, and another program measured it.')
  // That machines are lost there is how virtax is made, and its own page says so.
  const own = page.locator('a[href="https://docs.virtax.dev/setup/worker-failure"]')
  await expect(own).toHaveCount(1)
  await expect(page.locator('main p').filter({ has: own })).toContainText('virtax\'s page on a failed worker says: "Its machines can\'t be started on another worker, so you bring the worker back, and it starts its machines again."')
  await expect(page.locator('main .anew')).toHaveText(`There virtax alone lost the caller's connection, and a new one had an answer after ${anew!.least.text} to ${anew!.most.text}.`)
})

test('after the build that is handed in the hundred crashes of an earlier one open the proof, and can be read on every screen down to 320 px', async ({ page, run }) => {
  const { loads, version } = run('real-hundred') as unknown as Tally
  await page.goto('/evidence/')
  await expect(page.locator('h1')).toHaveText('The build I hand in held 10 of 10 and 50 of 50 rounds, and 23 of 25 crashes.')
  await expect(page.locator('main > section').first()).toHaveAttribute('id', 'handed-in')
  await expect(page.locator('main > section').nth(1)).toHaveAttribute('id', 'real-hundred')
  // Its first round is the one that the first page plays. The moving picture is of an earlier round, and stands at that one alone.
  await expect(page.locator('#real-hundred-round h2')).toHaveText('The first of the 100 crashes')
  await expect(page.locator('#real-hundred-round .moving')).toHaveCount(0)
  await expect(page.locator('#real .moving')).toHaveCount(1)
  // Its answers are packed. The links to them lead to the one file of them that lies open.
  await expect(page.locator('#real-hundred-round a[href*="/results/rented-4/open/h-001/guest.jsonl#L"]')).not.toHaveCount(0)
  const part = page.locator('#real-hundred')
  await expect(part.locator('p').first()).toHaveText(`I crashed its Linux under four loads, and restarted the server before each crash. The machine went on after 100 of 100 crashes. My third count of the same rounds says so of 93 and leaves 7 undecided. This was an earlier build, ${buildIn({ version })}.`)
  await expect(part.locator('td')).toHaveText(['25 of 25', '25 of 25', '25 of 25', '25 of 25'])
  await expect(part.locator('figcaption')).toContainText('from 1,842 to 3,535 ms. In 10 of them it was more than 3 s.')
  await expect(part.locator('p').last()).toContainText('If the rounds are independent and each has the same chance, the true share for crashes like these is at least 96.3%, with 95% confidence. My rounds cannot show that they are: it was one server, under four loads.')
  await expect(part.locator('p').last().locator('a').last()).toHaveAttribute('href', /\/tree\/[0-9a-f]{40}\/results\/rented-4$/)
  await expect(part.locator('svg.waits rect')).toHaveCount(100)
  // The 100-round build is what was crashed.
  expect(buildIn({ version }).startsWith(releaseIn(readFileSync(join(site, '..', 'docs', 'LIMITS.md'), 'utf8'))!)).toBe(true)
  for (const [width, height] of screens) {
    await page.setViewportSize({ width, height })
    const at = `at ${width}`
    expect.soft(await page.evaluate(() => document.documentElement.scrollWidth), at).toBeLessThanOrEqual(width)
    const { cut, small, hits, thin } = await part.evaluate((el) => {
      const box = (one: Element) => one.getBoundingClientRect()
      const words = [...el.querySelectorAll('svg text')]
      const share = box(el.querySelector('svg')!).width / 880
      const apart = (a: DOMRect, b: DOMRect) => a.right <= b.left || b.right <= a.left || a.bottom <= b.top || b.bottom <= a.top
      return {
        cut: [...el.querySelectorAll('h2, p, figcaption, svg, svg text, th, td')].filter((one) => box(one).left < 0 || box(one).right > innerWidth).map((one) => one.textContent!.slice(0, 40)),
        small: Math.min(...words.map((one) => parseFloat(getComputedStyle(one).fontSize) * share)),
        hits: words.filter((one) => words.some((other) => other !== one && !apart(box(one), box(other))) || [...el.querySelectorAll('rect')].some((bar) => !apart(box(one), box(bar)))).map((one) => one.textContent),
        thin: Math.min(...[...el.querySelectorAll('rect')].map((bar) => box(bar).width)),
      }
    })
    expect.soft(cut, at).toEqual([])
    expect.soft(small, `the letters of the drawing, ${at}`).toBeGreaterThanOrEqual(12)
    expect.soft(hits, `words that lie on one another or on a bar, ${at}`).toEqual([])
    expect.soft(thin, `a bar, ${at}`).toBeGreaterThan(1.2)
  }
  expect(loads!.each.map(({ name }) => name)).toEqual(['idle', 'net', 'disk', 'eight'])
})

test('each run is of a build from before the one that is handed in and says so, and the proof says whether that one was in the same crash', async ({ page, run }) => {
  const release = releaseIn(readFileSync(join(site, '..', 'docs', 'LIMITS.md'), 'utf8'))!
  await page.goto('/evidence/')
  expect(run('real-hundred').earlier).toBe(true)
  expect(buildIn(run('real-hundred'))).toMatch(new RegExp(`^${release}`))
  await expect(page.locator('#real-hundred-round > p', { hasText: 'This was my build' })).toHaveCount(0)
  for (const id of ids.filter((one) => one !== 'real-hundred')) {
    const data = run(id)
    expect(data.earlier, id).toBe(true)
    // git knows which one came first. It ends with an error when that is not so.
    execFileSync('git', ['merge-base', '--is-ancestor', buildIn(data), release], { cwd: site })
    await expect(page.locator(`#${id} > p`, { hasText: 'This was my build' })).toHaveText(id === 'real'
      ? /^This was my build [0-9a-f]+\. My later build [0-9a-f]+ did it again in \d+ of \d+ crashes\.$/
      : `This was my build ${buildIn(data)}. The table has no run of this crash with my later build ${buildIn(run('real-later'))}.`)
    await expect(page.locator(`#${id} > p`, { hasText: 'This was my build' })).toContainText(`my later build ${release}`, { ignoreCase: true })
  }
})

test('the caller waited twice, and the road and the chart say how long each time', async ({ page, run }) => {
  const { pause_ms, then_ms, silences } = run('three')
  expect(silences[1]![0]).toBe(silences[0]![1])
  expect(silences[1]![1] - silences[1]![0]).toBe(then_ms)
  await page.goto('/?run=three')
  await expect(page.locator('.road .silence p')).toHaveText([`No answer for ${shown(pause_ms)} ms.`, `The next one took ${shown(then_ms!)} ms more.`])
  await page.goto('/evidence/')
  const chart = page.locator('svg[data-run="three"]')
  await expect(chart.locator('rect.silence')).toHaveCount(2)
  await expect(chart.locator('.silence + .note')).toHaveText([`no answer for ${shown(pause_ms)} ms`, `${shown(then_ms!)} ms`])
  // The answer between them is not under the ground of the second one.
  expect(await chart.locator('.end').evaluateAll((all) => all.every((end) => end.compareDocumentPosition(end.parentElement!.querySelector('.silence ~ .silence')!) === Node.DOCUMENT_POSITION_PRECEDING))).toBe(true)
  // The two words over it keep clear of each other. A phone has room for the first alone.
  const [first, second] = await chart.locator('.silence + .note').evaluateAll((all) => all.map((text) => { const { left, right } = text.getBoundingClientRect(); return { left, right } }))
  expect(second!.left - first!.right).toBeGreaterThan(8)
  await page.setViewportSize({ width: 390, height: 844 })
  await expect(chart.locator('.silence + .note').first()).toBeVisible()
  await expect(chart.locator('.silence + .note').last()).toBeHidden()
})

test('where virtax alone ran on another computer, the proof names both processors', async ({ page, run }) => {
  await page.goto('/evidence/')
  let apart = 0
  await expect(page.locator('#three > p').first()).toContainText(` virtax alone ran on ${dayOf(run('three').plain)}, on another computer. `)
  for (const id of ['three', 'real', 'one']) {
    const { cpu, plain } = run(id)
    const said = page.locator(`#${id} > p`, { hasText: 'The processor of' })
    if (cpu === plain.cpu) await expect(said).toHaveCount(0)
    else {
      await expect(said).toHaveText(`The processor of the computer with virtax alone was an ${plain.cpu}, and the one of my run an ${cpu}.`)
      apart += 1
    }
  }
  expect(apart).toBe(1)
})

test('every number on it comes from a file of a round', async ({ page }) => {
  let checked = 0
  for (const path of ['/', '/?run=three', '/?run=real', '/?run=one', '/evidence/']) {
    await page.goto(path)
    await expect(page.locator('h1')).toBeVisible()
    if (path !== '/evidence/') await expect(page.locator('.crash')).toBeEnabled()
    const text = await said(page)
    expect(unknown(text, sources(recorded, await named(page), path)), path).toEqual([])
    checked += numbersIn(text).length
  }
  expect(checked).toBeGreaterThan(100)
})

test('no word of a chart lies on its line, on a wide screen and on a phone', async ({ page }) => {
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 })
    await page.goto('/evidence/')
    const hits = await page.locator('svg.chart').evaluateAll((all) => all.flatMap((svg) => {
      const line = svg.querySelector<SVGPathElement>('path.count')!
      const space = line.getScreenCTM()!
      const length = line.getTotalLength()
      const points = Array.from({ length: 1500 }, (_, i) => line.getPointAtLength((length * i) / 1499).matrixTransform(space))
      return [...svg.querySelectorAll('text')].filter((el) => {
        const { left, right, top, bottom } = el.getBoundingClientRect()
        // The box of a line of text has some room over and under its letters.
        const room = (bottom - top) * 0.22
        return points.some(({ x, y }) => x > left && x < right && y > top + room && y < bottom - room)
      }).map((el) => `${svg.getAttribute('aria-labelledby')}: ${el.textContent}`)
    }))
    expect(hits, `at ${width}`).toEqual([])
  }
})

// Read from git at the commit that the link names, as a visitor of the repository gets it.
for (const id of ids)
  for (const size of [{ width: 1440, height: 900 }, { width: 768, height: 1024 }, { width: 390, height: 844 }])
    test(`${id} at ${size.width} x ${size.height}: nowhere on the road is more than a third of a screen without a word`, async ({ page }) => {
      const { screens, from } = await emptiest(page, `/?run=${id}`, size)
      expect(screens, `it begins at ${from}`).toBeLessThanOrEqual(1 / 3)
    })

// The label says that this is a recording. When the server has fallen it has to be read as well as before.
test('no crack runs through the words of the label or of the second button, or through the arrow, on every screen', { tag: '@picture' }, async ({ page }) => {
  test.slow()
  await page.clock.install({ time: 0 })
  for (const path of ['/', '/?run=three'])
    for (const [width, height] of [[1920, 1080], [1440, 900], [1024, 768], [834, 1194], [820, 1180], [768, 1024], [430, 932], [390, 844], [360, 740]] as const) {
      await page.setViewportSize({ width, height })
      await page.clock.resume()
      await page.goto(path)
      await page.clock.runFor(8000)
      // Else it goes on between two pictures, and on a slow computer the server is back in the second one.
      await page.clock.pauseAt((await page.evaluate(() => Date.now())) + 1000)
      await page.locator('.crash').click()
      await page.clock.runFor(900)
      await expect(page.locator('.server[data-hit]')).not.toHaveCount(0)
      // Without the words themselves: only the ground on which they lie.
      await page.addStyleTag({ content: '.label, .down { visibility: hidden } .other a { color: transparent; text-decoration: none }' })
      const seen: { what: string; clip: Clip; before: Buffer }[] = []
      for (const what of ['.label', '.other a:visible', '.down']) {
        // The second button has a ground of its own, as far as its words go.
        const clip = what.startsWith('.other')
          ? await page.locator(what).evaluate((el) => {
              const words = document.createRange()
              words.selectNodeContents(el)
              const { x, y, width, height } = words.getBoundingClientRect()
              return { x, y, width, height }
            })
          : (await page.locator(what).boundingBox())!
        seen.push({ what, clip, before: await page.screenshot({ clip }) })
      }
      await page.addStyleTag({ content: '.crack { visibility: hidden }' })
      for (const { what, clip, before } of seen) expect.soft(await differs(page, before, await page.screenshot({ clip })), `${path} at ${width} x ${height}: ${what}`).toBe(0)
    }
})

test('every link to a file leads to lines that git holds, and they hold what the link says', async ({ page, run }) => {
  test.slow()
  const files = new Map<string, string[]>()
  const held = (commit: string, path: string): string[] => {
    const at = `${commit}:${path}`
    if (!files.has(at)) files.set(at, spawnSync('git', ['show', at], { cwd: site, encoding: 'utf8', maxBuffer: 1 << 28 }).stdout.split('\n'))
    return files.get(at)!
  }
  let [checked, derived, waits, fresh] = [0, 0, 0, 0]
  const whole: string[] = []
  for (const path of ['/', '/?run=three', '/?run=real', '/?run=one', '/evidence/']) {
    await page.goto(path)
    if (path !== '/evidence/') await expect(page.locator('.crash')).toBeEnabled()
    const links = await page.locator('a[href*="/blob/"]').evaluateAll((all) => all.map((a) => ({
      href: a.getAttribute('href')!,
      anew: a.closest('.anew') !== null,
      // On the road the text of the line stands beside the link, and the link has the name of the file.
      text: (a.closest('.events > li')?.querySelector('code') ?? a).textContent!.trim(),
    })))
    expect(links.length).toBeGreaterThan(2)
    for (const { href, text, anew } of links) {
      const [, commit, file, from, to] = /\/blob\/([0-9a-f]{40})\/([^#]+)(?:#L(\d+)(?:-L(\d+))?)?(?:#[a-z][a-z0-9-]*)?$/.exec(href)!
      // The whole text of a session, and what the page of limits names, are whole files and no line.
      if (!from) {
        expect(held(commit!, file!).join('').trim(), href).not.toBe('')
        whole.push(file!)
        // A part of a file has the words of a heading for its name.
        const part = /#([a-z][a-z0-9-]*)$/.exec(href)?.[1]
        const heads = held(commit!, file!).flatMap((line) => /^#+ (.*)$/.exec(line)?.[1]!.toLowerCase().replace(/[^\w -]/g, '').replaceAll(' ', '-') ?? [])
        if (part) expect(heads, href).toContain(part)
        continue
      }
      const lines = held(commit!, file!).slice(Number(from) - 1, Number(to ?? from)).join('\n')
      // For one server it was counted how often virtax alone lost the machine, and the page says how often it went on.
      const waited = /^about (\d+\.\d) s$|^([\d,]+) ms$/.exec(text)
      if (waited) {
        // The connection that was lost has no end. What the page says of virtax alone is when a new one had its first answer.
        if (anew) {
          expect(/"new_connection_ms": ?(\d+)/.exec(lines)?.[1], href).toBe(waited[2]!.replaceAll(',', ''))
          expect(lines, href).toMatch(/"case": ?"panic".*"connection_(reset|closed)".*"verdict": ?"FAIL"/)
          fresh += 1
          continue
        }
        // The longest wait. The rows have it in seconds or in ms, and the page says what the row says. Where a series has a table
        // of its waits, the longest one of a crash is the last number of its row.
        const [, s, plain, last] = /silent for ([\d.]+) s\b|"silence_ms": ?(\d+)|^\S+(?: +[\d,]+)* +([\d,]+)$/.exec(lines)!
        const ms = plain ?? last?.replaceAll(',', '')
        expect([s, ms], href).toEqual([waited[1], waited[2]?.replaceAll(',', '')])
        waits += 1
        continue
      }
      const holds = /^0 of \d+$/.test(text) && to ? ['lost', text.split(' ').at(-1)!] : text === 'started again' ? [''] : /^A fourth/.test(text) ? ['fourth server', 'stays up'] : /^[\d,.]+( of [\d,]+| m?s)?$/.test(text) ? text.replaceAll(',', '').match(/[\d.]+/g)! : [text]
      expect(lines.trim(), href).not.toBe('')
      checked += 1
      // One form of a round has its times in ns, and the page counts them from the first question on. It says so over its rows.
      const since = (row: string) => Number(/"ns": (\d+)/.exec(row)?.[1])
      if (Math.floor((since(lines) - since(held(commit!, file!)[0]!)) / 1e6) === Number(text.replaceAll(',', ''))) {
        derived += 1
        continue
      }
      for (const one of holds) expect(lines, `${href}: ${text}`).toContain(one)
    }
  }
  await expect(page.locator('figure:has([data-control="one"]) caption')).toContainText('The file has its times in ns. Here they are in ms from the first question on.')
  console.log(`links read from git: ${checked}, files: ${files.size}, times worked out from ns: ${derived}`)
  const talk = run('session') as unknown as Session
  // The files that the page of limits leads to, in its order: those of this commit, itself for a link to one of its parts, and those that
  // it names in another commit of this repository. A folder has another kind of link.
  const limits = [...readFileSync(join(site, '..', 'docs', 'LIMITS.md'), 'utf8').matchAll(/\]\(([^\s)#]*)(?:#[^\s)]*)?\)/g)].flatMap(([, to]) => {
    const pinned = /^https:\/\/github\.com\/StephenSook\/as-you-were\/blob\/[0-9a-f]{40}\/(.+)$/.exec(to!)?.[1]
    if (pinned || to!.startsWith('https:')) return pinned ? [pinned] : []
    const own = to ? posix.join('docs', to) : 'docs/LIMITS.md'
    return statSync(join(site, '..', own)).isFile() ? [own] : []
  })
  // Between them the one on the writes that virtax alone kept.
  // First the page of the crashes in five other ways, and the third count of the hundred.
  expect(whole).toEqual(['results/rented-12/README.md', 'results/rented-4/README.md', ...[talk, talk.plain].map(({ folder, file }) => `${folder}/${file}`), 'results/rented-controls-2/README.md', ...limits])
  const rounds = JSON.parse(readFileSync(join(site, 'rounds.json'), 'utf8')) as object
  expect(fresh).toBe(2)
  // Each series whose wait was measured has the longest one in the table.
  const longest = Object.keys(rounds).flatMap((id) => (run(id) as Tally).longest ?? [])
  // Those of the second caller stand below the table once more, and the one of the round that is shown beside its chart.
  expect(waits).toBe(longest.length + longest.filter(({ round }) => round).length + 1)
  expect(derived).toBeLessThan(checked / 5)
  expect(checked).toBeGreaterThan(200)
})
