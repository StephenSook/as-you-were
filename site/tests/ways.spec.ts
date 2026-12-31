// Every link and every button of the first page, pressed one after the other on the recorded page as GitHub Pages has it. A way that
// leads to a run without a film, to a page that is not there or to a line that no commit holds is a fault.
import { spawnSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import type { Page } from '@playwright/test'
import { newsURL } from '../src/live/data.ts'
import { expect, folder, inFolder, still, test } from './serve.ts'

test.use({ built: inFolder, base: folder })
test.skip(!!process.env.BASE, 'BASE names one built page, and it lies where it lies')

const root = join(import.meta.dirname, '..', '..')
const all = 'a[href], button'
const front = (JSON.parse(readFileSync(join(import.meta.dirname, '..', 'package.json'), 'utf8')) as { repository: string }).repository

async function open(page: Page, path: string, played: boolean): Promise<void> {
  await page.goto(path)
  await expect(page.locator('html[data-loader="done"] .crash')).toBeEnabled({ timeout: 10_000 })
  if (!played) return
  await page.locator('.crash').click()
  await expect(page.locator('.stage[data-told] .after')).toBeVisible({ timeout: 15_000 })
}

for (const path of ['./', './?run=three'])
  test(`${path}: each link and each button of it does what it says, on a wide screen and on a phone`, async ({ page, baseURL }) => {
    test.setTimeout(240_000)
    const own = baseURL!
    const wrong: string[] = []
    const outside = new Set<string>()
    let at = ''
    page.on('response', (answer) => answer.status() >= 400 && wrong.push(`${at}: ${answer.status()} for ${answer.url()}`))
    page.on('pageerror', (error) => wrong.push(`${at}: ${error.message}`))
    // Nothing of these tests goes out. With this answer the browser stays where it is.
    await page.route((url) => !url.href.startsWith(own) && url.protocol.startsWith('http'), async (route) => {
      outside.add(route.request().url().split('#')[0]!)
      await route.fulfill({ status: 204 })
    })

    // What is pressed at one of the two sizes at least, and what is there at all.
    const pressed = new Set<string>()
    const there = new Set<string>()
    for (const [width, height] of [[1440, 900], [390, 844]] as const) {
      await page.setViewportSize({ width, height })
      await open(page, path, true)
      const found = await page.locator(all).evaluateAll((every) => every.map((el) => ({
        what: `${el.tagName} "${(el.textContent!.trim() || el.getAttribute('aria-label'))!.replace(/\s+/g, ' ')}" ${el.getAttribute('href') ?? ''}`,
        href: el.getAttribute('href'),
        part: el.matches('.crash') ? 'crash' : el.matches('.again') ? 'again' : el.closest('.rail') ? 'rail' : el.closest('.close') ? 'close' : el.closest('.notes') ? 'top' : el.closest('.road') ? 'road' : el.closest('.after') || el.matches('.recovery') ? 'after' : 'stage',
        seen: el.getClientRects().length > 0,
      })))
      expect(found.length).toBeGreaterThan(15)
      let [fresh, crashed] = [true, true]
      for (const [i, { what, href, part, seen }] of found.entries()) {
        // The crash itself was pressed when the page was opened.
        if (part === 'crash') continue
        // A way to the run that is shown is not offered.
        if (!seen && href && new URL(href, new URL(path, own)).href === new URL(path, own).href) continue
        there.add(what)
        if (!seen) continue
        at = `${what} at ${width}`
        // A way that led to another page has to be gone back first. What the crash brings needs the crash.
        const needs = part === 'after' || part === 'again'
        if (!fresh || (needs && !crashed)) {
          await open(page, path, needs)
          crashed = needs
        }
        fresh = true
        const one = page.locator(all).nth(i)
        if (part === 'road') {
          // A line of a raw file. Each is held against the commit in the link.
          const before = page.url()
          await one.evaluate((a: HTMLElement) => a.click())
          await expect.poll(() => outside.has(href!.split('#')[0]!), { message: at }).toBe(true)
          expect(page.url(), at).toBe(before)
          pressed.add(what)
          continue
        }
        if (part === 'close') await page.evaluate(() => scrollTo(0, document.documentElement.scrollHeight))
        else if (part === 'top' || part === 'rail') await page.locator('.down').evaluate((a: HTMLElement) => a.click())
        else await page.evaluate(() => scrollTo(0, 0))
        // The scene follows the scroll. A click before it is there would scroll the page away again.
        await expect.poll(() => one.evaluate((el) => {
          const { left, right, top, bottom } = el.getBoundingClientRect()
          return left >= -1 && right <= innerWidth + 1 && top >= -1 && bottom <= innerHeight + 1
        }), { message: `${at}: it comes into the window` }).toBe(true)
        await still(page)
        const words = page.locator('.recovery .part')
        const was = part === 'after' && href === null ? await words.textContent() : ''
        await one.click({ timeout: 5_000 })
        pressed.add(what)
        if (part === 'again') {
          await expect(page.locator('.after'), at).toBeHidden()
          await expect(page.locator('.crash'), at).toContainText('Waiting for answer')
          fresh = false
          continue
        }
        if (href === null) {
          await expect.poll(() => words.textContent(), { message: at }).not.toBe(was)
          continue
        }
        const to = new URL(href, new URL(path, own))
        if (!to.href.startsWith(own)) {
          await expect.poll(() => outside.has(to.href.split('#')[0]!), { message: at }).toBe(true)
          continue
        }
        if (to.pathname === new URL(own).pathname && !to.search && to.hash) {
          // A place on this page.
          await expect.poll(() => page.evaluate(() => scrollY), { message: at }).toBeGreaterThan(100)
          expect(await page.locator(`[id="${to.hash.slice(1)}"]`).count(), at).toBe(1)
          // The page drives there by itself. The next press waits until it has arrived.
          await still(page)
          continue
        }
        fresh = false
        // The link of the other servers has the name of their run only when the scripts are there, so the address is the one that came.
        await page.waitForLoadState()
        await expect(page.locator('h1'), at).toBeVisible()
        const came = new URL(page.url())
        expect(came.href.startsWith(own), `${at} leads to ${came.href}`).toBe(true)
        if (came.hash) await expect(page.locator(came.hash), at).toHaveCount(1)
        if (came.pathname === new URL(own).pathname) {
          await expect(page.locator(`.stage[data-run="${came.searchParams.get('run') ?? 'real-hundred'}"] .crash`), at).toBeEnabled({ timeout: 10_000 })
          await expect(page.locator('.notice'), at).toHaveCount(0)
        }
        expect(await page.locator('body').innerText(), at).not.toMatch(/could not be loaded|does not exist/)
      }
      // What makes room for the result is there only before the crash.
      for (const [i, { what, href, seen }] of found.entries()) {
        if (seen || !href || pressed.has(what) || !there.has(what)) continue
        await open(page, path, false)
        const one = page.locator(all).nth(i)
        if (!(await one.isVisible())) continue
        await one.click({ timeout: 5_000 })
        await expect(page, `${what} at ${width}`).toHaveURL(new URL(href, new URL(path, own)).href)
        pressed.add(what)
      }
      // The run held at a moment: the line of the raw file for each side, and the button that lets it go on.
      await page.goto('about:blank')
      await page.goto(`${path}#silence`)
      const held = page.locator('html[data-loader="done"] .stage[data-moved]')
      await expect(held).toBeVisible({ timeout: 10_000 })
      const lines = await held.locator('.label a').all()
      expect(lines).toHaveLength(2)
      for (const line of lines) {
        const href = (await line.getAttribute('href'))!
        at = `${href} at ${width}`
        outside.delete(href.split('#')[0]!)
        await line.click()
        await expect.poll(() => outside.has(href.split('#')[0]!), { message: at }).toBe(true)
      }
      await held.locator('.moment button').click()
      pressed.add('BUTTON "Play on" ')
      await expect(held).toHaveCount(0)
      await expect(page.locator('.stage[data-played] .after')).toBeVisible({ timeout: 20_000 })
    }
    expect([...there].filter((what) => !pressed.has(what)), 'never pressed at any of the two sizes').toEqual([])
    expect(wrong).toEqual([])

    // The files and the folders outside are those of this repository, at a commit that has them.
    expect(outside.size).toBeGreaterThan(1)
    // The front of the repository, and else a file or a folder of it.
    expect([...outside]).toContain(front)
    // The live page asks for its news. No other page asks another address for anything.
    for (const url of [...outside].filter((one) => one !== front && one !== newsURL)) {
      const [, commit, file] = /^https:\/\/github\.com\/[^/]+\/[^/]+\/(?:blob|tree)\/([0-9a-f]{40})\/([^#]+)$/.exec(url) ?? []
      expect(file, url).toBeTruthy()
      expect(spawnSync('git', ['cat-file', '-e', `${commit}:${decodeURIComponent(file!)}`], { cwd: root }).status, url).toBe(0)
    }
  })
