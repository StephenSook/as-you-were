import type { Page } from '@playwright/test'
import { contrast } from '../scripts/tokens.ts'
import { aroundPause, expect, shown, test } from './serve.ts'

type Seen = { click: number; counts: [number, string][]; falls: Record<string, number> }

// Notes in the page every number that the stage shows and every fall of a server, with the page's own clock.
async function watch(page: Page): Promise<void> {
  await expect(page.locator('.crash')).toBeEnabled()
  await page.evaluate(() => {
    const seen = { click: 0, counts: [] as [number, string][], falls: {} as Record<string, number> }
    Object.assign(window, { seen })
    const count = document.querySelector('.count')!
    new MutationObserver(() => seen.counts.push([performance.now(), count.textContent ?? ''])).observe(count, {
      childList: true,
      characterData: true,
      subtree: true,
    })
    for (const server of document.querySelectorAll<HTMLElement>('.server')) {
      new MutationObserver(() => {
        const n = server.dataset.server!
        if (server.dataset.state === 'down') seen.falls[n] = (seen.falls[n] ?? 0) + 1
      }).observe(server, { attributes: true, attributeFilter: ['data-state'] })
    }
    document.querySelector('.crash')!.addEventListener('click', () => (seen.click ||= performance.now()), { capture: true })
  })
}

const seen = (page: Page) => page.evaluate(() => (window as unknown as { seen: Seen }).seen)
const digits = (text: string) => Number(text.replaceAll(',', ''))

test('three servers stand, and after the press the count goes on at the run\'s own time', async ({ page, run }) => {
  const data = run('three')
  const { before, after } = aroundPause(data)
  await page.goto('/')
  await expect(page.locator('.server')).toHaveCount(data.servers)
  await expect(page.locator('.server[data-state="running"] > .bar')).toHaveCount(3)
  await expect(page.locator('h1')).toHaveText('Crash all three servers. The work goes on.')
  await expect(page.locator('.label')).toHaveText('Made-up sample of 3 servers. Not a run.')
  // Of a made-up run no button says that it was recorded.
  await expect(page.locator('.crash')).toHaveText('Crash all three')

  await watch(page)
  await page.locator('.crash').click()
  await expect(page.locator('.after')).toBeVisible({ timeout: 15_000 })
  // The result is what became of the machines, and beside it the same of virtax alone. It is not a time.
  await expect(page.locator('.after')).toHaveText(`${data.went_on.value} of ${data.of.value} machines went on, in ${data.rounds.value} run${data.rounds.value === 1 ? '' : 's'}. virtax v0.1.19 alone: ${data.plain.went_on.value} of ${data.plain.of.value}. See the proof, or count a hundred crashes`)
  expect(await page.locator('.after a').evaluateAll((all) => all.map((a) => a.getAttribute('href')))).toEqual(['evidence/', 'count/'])

  const { click, counts } = await seen(page)
  // A computer with much to do can miss the picture with exactly the next number. time.spec.ts sees that one, for there the clock waits.
  const next = counts.find(([t, text]) => t > click && digits(text) >= after)!
  // Between the press and the next number the count stands at the last one before the crash.
  expect(counts.filter(([t]) => t > click && t < next[0]).map(([, text]) => digits(text)).filter((n) => n !== before)).toEqual([])
  // Not later than the plan allows, and not sooner than the run was silent.
  expect(next[0] - click).toBeLessThanOrEqual(data.pause_ms + 500)
  expect(next[0] - click).toBeGreaterThanOrEqual(data.pause_ms - 100)
  await expect(page.locator('.server[data-state="second"]')).toHaveCount(3)
})

// The test moves the clock of the page, so a slow browser shows as many moments as a fast one.
test('while a server is down its memory bar stays lit and still', async ({ page }) => {
  test.slow()
  await page.clock.install({ time: 0 })
  await page.goto('/')
  await page.clock.pauseAt(60_000)
  await watch(page)
  const watched = page.evaluate(async () => {
    const place = (bar: Element) => JSON.stringify(bar.getBoundingClientRect())
    const bars = [...document.querySelectorAll('.server > .bar')]
    const first = bars.map(place)
    document.querySelector<HTMLElement>('.crash')!.click()
    const looks: { down: number; opacity: string; moving: number; same: boolean }[] = []
    const until = performance.now() + 3000
    while (performance.now() < until) {
      await new Promise(requestAnimationFrame)
      bars.forEach((bar, i) => {
        if (bar.parentElement!.dataset.state !== 'down') return
        looks.push({ down: i, opacity: getComputedStyle(bar).opacity, moving: bar.getAnimations().length, same: place(bar) === first[i] })
      })
    }
    return looks
  })
  await page.clock.runFor(3100)
  const looks = await watched
  expect(new Set(looks.map((look) => look.down)).size).toBe(3)
  expect(looks.length).toBeGreaterThan(80)
  expect(looks.filter((look) => look.opacity !== '1' || look.moving !== 0 || !look.same)).toEqual([])
})

// The colour of the floor at places of the screen, as the light sheet and the ground behind it give it.
const floor = (page: Page, places: [number, number][]) =>
  page.evaluate((places) => {
    const sheet = document.querySelector<HTMLCanvasElement>('.light')!
    const pen = sheet.getContext('2d')!
    const ground = getComputedStyle(document.querySelector('.world')!).backgroundColor
    const share = sheet.width / sheet.offsetWidth
    return places.map(([x, y]) => {
      const [r, g, b, a] = pen.getImageData(Math.round(x * share), Math.round(y * share), 1, 1).data
      return a === 0 ? ground : `rgb(${r}, ${g}, ${b})`
    })
  }, places)

test('at the crash the light of the page goes into the memory, and it comes out again', async ({ page }) => {
  await page.goto('/')
  await expect(page.locator('.crash')).toBeEnabled()
  const [teal, deep] = await page.evaluate(() => {
    const probe = document.createElement('i')
    document.body.append(probe)
    return ['--teal', '--deep'].map((name) => {
      probe.style.color = `var(${name})`
      return getComputedStyle(probe).color
    })
  })
  const bar = (await page.locator('.server[data-server="1"] > .bar').boundingBox())!
  // The four corners of the screen, and the floor beside the foot of the first memory.
  const corners: [number, number][] = [[3, 90], [1436, 90], [3, 895], [1436, 895]]
  const foot: [number, number] = [bar.x - 60, bar.y + bar.height - 12]
  expect(await floor(page, [...corners, foot])).toEqual([teal, teal, teal, teal, teal])
  await page.locator('.crash').click()
  await page.waitForTimeout(700)
  expect(await floor(page, [...corners, foot])).toEqual([deep, deep, deep, deep, teal])
  await expect(page.locator('.after')).toBeVisible({ timeout: 15_000 })
  expect(await floor(page, [...corners, foot])).toEqual([teal, teal, teal, teal, teal])
})

test('a run with one server draws one server and never says "all"', async ({ page, run }) => {
  const data = run('one')
  expect(data.servers).toBe(1)
  await page.goto('/?run=one')
  await expect(page.locator('.stage[data-run="one"]')).toBeVisible()
  await expect(page.locator('.server')).toHaveCount(1)
  await expect(page.locator('h1')).toHaveText('A virtax server crashes, and its machine goes on.')
  await expect(page.locator('.crash')).toHaveText('Crash it')
  await expect(page.locator('.label')).toHaveText('Made-up sample of 1 server. Not a run.')
  // The words of the page. The log lines of the run below may say what they like.
  expect(await page.locator('.stage').innerText()).not.toMatch(/\ball\b/i)
  expect(await page.locator('.road h2, .rail').allInnerTexts()).not.toContainEqual(expect.stringMatching(/\ball\b/i))
})

const hex = (rgb: string) => `#${rgb.match(/\d+/g)!.slice(0, 3).map((part) => Number(part).toString(16).padStart(2, '0')).join('')}`

// The light goes out and comes back over the page as an edge. When it gets to the headline depends on the screen and on the servers.
for (const [id, width, height] of [['three', 1440, 900], ['three', 768, 1024], ['three', 390, 844], ['one', 1920, 1080]] as const)
  test(`${id} at ${width} x ${height}: the headline changes its colour with the edge of the light, so it can be read all the time`, async ({ page, run }) => {
    test.slow()
    const data = run(id)
    await page.setViewportSize({ width, height })
    await page.clock.install({ time: 0 })
    await page.goto(id === 'three' ? '/' : `/?run=${id}`)
    // From here on the time stands between two steps, however fast the computer is.
    await page.clock.pauseAt(60_000)
    await expect(page.locator('.crash')).toBeEnabled()
    const box = (await page.locator('h1').boundingBox())!
    const places = [0.3, 0.5, 0.7].map((share): [number, number] => [Math.round(box.x + box.width * share), Math.round(box.y + box.height / 2)])
    await page.locator('.crash').click()
    const poor: string[] = []
    const inks = new Set<string>()
    for (let ms = 0; ms < data.pause_ms + 2500; ms += 20) {
      await page.clock.runFor(20)
      const grounds = await floor(page, places)
      const ink = await page.locator('h1').evaluate((el) => getComputedStyle(el).color)
      inks.add(ink)
      const worst = Math.min(...grounds.map((ground) => contrast(hex(ink), hex(ground))))
      if (worst < 3) poor.push(`${ms} ms: ${ink} on ${grounds.join(' / ')} = ${worst.toFixed(1)}`)
    }
    expect(inks.size).toBe(2)
    // Two edges go by, and each of them is there for one of these moments.
    expect(poor.length, poor.join('\n')).toBeLessThanOrEqual(2)
  })

// The headline for one server of virtax is the longest one.
for (const servers of [1, 3])
  test(`with ${servers} server${servers === 1 ? '' : 's'} the headline stays clear of the name and inside the screen, at every width`, async ({ page, run }) => {
    const id = servers === 1 ? 'one' : 'three'
    await page.route(`**/data/${id}.json`, (route) => route.fulfill({ json: { ...run(id), machine: { n: 1, of: 2 } } }))
    await page.goto(`/?run=${id}`)
    await expect(page.locator(`.stage[data-run="${id}"]`)).toBeVisible()
    if (servers === 1) await expect(page.locator('h1')).toHaveText('A virtax server crashes, and its machines go on.')
    // The name flies in with the entrance.
    await expect(page.locator('html[data-loader="done"]')).toBeAttached({ timeout: 10_000 })
    for (const width of [1920, 1440, 1280, 1024, 901, 768, 390, 360]) {
      await page.setViewportSize({ width, height: width > 900 ? 900 : 844 })
      const { name, line } = await page.evaluate(() => {
        const box = (el: Element) => {
          const range = document.createRange()
          range.selectNodeContents(el)
          const { left, right, top, bottom } = range.getBoundingClientRect()
          return { left, right, top, bottom }
        }
        return { name: box(document.querySelector('.name')!), line: box(document.querySelector('h1')!) }
      })
      expect(line.left, `left at ${width}`).toBeGreaterThanOrEqual(8)
      expect(line.right, `right at ${width}`).toBeLessThanOrEqual(width - 8)
      expect(line.left - name.right >= 12 || line.top >= name.bottom, `name and headline at ${width}: ${JSON.stringify({ name, line })}`).toBe(true)
    }
  })

test('at the name stands what this is, clear of the name, the headline and the number on every screen', async ({ page }) => {
  test.slow()
  for (const path of ['/', '/?run=one', '/?run=real']) {
    await page.goto(path)
    await expect(page.locator('html[data-loader="done"] .crash')).toBeEnabled({ timeout: 10_000 })
    for (const [width, height] of [[1920, 1080], [1440, 900], [1280, 720], [1100, 700], [1024, 768], [768, 1024], [641, 900], [414, 896], [390, 844], [375, 667], [360, 740], [320, 568]] as const) {
      await page.setViewportSize({ width, height })
      const at = `${path} at ${width} x ${height}`
      await expect(page.locator('.about')).toHaveText(width > 640 ? 'a change to virtax, which runs virtual machines' : 'a change to virtax', { useInnerText: true })
      const [about, ...others] = await page.evaluate(() => ['.about', '.name', 'h1', '.count', '.beam'].map((what) => {
        // The letters themselves: a line can be as wide as the screen.
        const words = document.createRange()
        words.selectNodeContents(document.querySelector(`.stage ${what}`)!)
        const { left, right, top, bottom } = words.getBoundingClientRect()
        return { what, left, right, top, bottom }
      }))
      expect.soft(about!.left, at).toBeGreaterThanOrEqual(8)
      expect.soft(about!.right, at).toBeLessThanOrEqual(width - 8)
      for (const other of others) {
        const apart = about!.left - other.right >= 12 || other.left - about!.right >= 12 || about!.top >= other.bottom - 1 || about!.bottom <= other.top + 1
        expect.soft(apart, `${other.what}, ${at}: ${JSON.stringify({ about, other })}`).toBe(true)
      }
    }
  }
})

// A browser can know where something is and still paint it elsewhere, or not at all. So this looks at the picture: where the
// layout says that the cracks and the words of the panic are, the picture changes when they are taken away.
test('the cracks and the words of the panic are in the picture, at their own place', { tag: '@picture' }, async ({ page }) => {
  test.slow()
  await page.clock.install({ time: 0 })
  await page.goto('/')
  await page.clock.pauseAt(60_000)
  await page.locator('.crash').click()
  await page.clock.runFor(900)
  await expect(page.locator('.server[data-hit]')).toHaveCount(3)
  for (const what of ['.panic', '.crack'])
    for (const i of [0, 1, 2]) {
      const el = page.locator(what).nth(i)
      const clip = await el.evaluate((el) => {
        const { x, y, width, height } = el.getBoundingClientRect()
        return { x, y, width, height }
      })
      const there = await page.screenshot({ clip })
      if (i === 0) expect(there.equals(await page.screenshot({ clip })), 'the picture stands still').toBe(true)
      await el.evaluate((el) => ((el as HTMLElement).style.visibility = 'hidden'))
      expect(there.equals(await page.screenshot({ clip })), `${what} of server ${i + 1}`).toBe(false)
      await el.evaluate((el) => ((el as HTMLElement).style.visibility = ''))
    }
})

// Not every run goes on until the server is whole again. Then the fallen one still lies there at the end, with the cracks around it.
test('the result can be read when the first server still lies on the ground', async ({ page, run }) => {
  const data = run('one')
  await page.route('**/data/one.json', (route) => route.fulfill({ json: { ...data, events: data.events.filter((e) => !['full_server', 'protected'].includes(e.step)) } }))
  for (const [width, height] of [[1440, 900], [390, 844]] as const) {
    await page.setViewportSize({ width, height })
    await page.goto('/?run=one')
    await page.locator('.crash').click()
    await expect(page.locator('.after')).toBeVisible({ timeout: 15_000 })
    await expect(page.locator('.server')).toHaveAttribute('data-state', 'second')
    const { ground, ink, over } = await page.locator('.after').evaluate((el) => ({
      ground: getComputedStyle(el).backgroundColor,
      ink: getComputedStyle(el).color,
      over: document.querySelector('.first .top')!.getBoundingClientRect().bottom - el.getBoundingClientRect().top,
    }))
    expect(ground).toMatch(/^rgb\(/)
    expect(contrast(hex(ink), hex(ground))).toBeGreaterThanOrEqual(4.5)
    expect(over).toBeLessThanOrEqual(6)
  }
})

// It stands where the edge of the light goes by, so it has a ground of its own and goes dark together with its words.
test('the words of the second button can be read in the light and in the silence', async ({ page }) => {
  await page.goto('/')
  await expect(page.locator('html[data-loader="done"] .crash')).toBeEnabled({ timeout: 10_000 })
  const grounds: string[] = []
  for (const light of ['running', 'silent']) {
    if (light === 'silent') await page.locator('.crash').click()
    await expect(page.locator(`.world[data-ground="${light}"]`)).toBeAttached()
    const { ground, ink } = await page.locator('.other a:visible').evaluate((el) => ({ ground: getComputedStyle(el).backgroundColor, ink: getComputedStyle(el).color }))
    expect(ground).toMatch(/^rgb\(/)
    expect(contrast(hex(ink), hex(ground)), light).toBeGreaterThanOrEqual(4.5)
    grounds.push(ground)
  }
  expect(new Set(grounds).size).toBe(2)
})

test('the beam and the number keep clear of the edges of every screen', async ({ page }) => {
  test.slow()
  for (const path of ['/', '/?run=one'])
    for (const [width, height] of [[1920, 1080], [1440, 900], [1280, 720], [768, 1024], [390, 844], [360, 740]] as const) {
      await page.setViewportSize({ width, height })
      await page.goto(path)
      await expect(page.locator('html[data-loader="done"]')).toBeAttached({ timeout: 10_000 })
      for (const what of ['.beam .front', '.beam .top', '.count']) {
        // The digits themselves: their line is as wide as the beam.
        const box = await page.locator(what).evaluate((el) => {
          const range = document.createRange()
          range.selectNodeContents(el)
          const { x, width } = (el.textContent ? range : el).getBoundingClientRect()
          return { x, width }
        })
        expect.soft(box.x, `${path} at ${width}: ${what} on the left`).toBeGreaterThanOrEqual(width * 0.008)
        expect.soft(box.x + box.width, `${path} at ${width}: ${what} on the right`).toBeLessThanOrEqual(width * 0.992)
      }
    }
})

// The words of the panic lie on the side of the fallen server. Its upper part is lit by the memory, and there they cannot be read.
test('the words of the panic stay on their server and clear of the glow, on every screen', async ({ page }) => {
  test.slow()
  await page.clock.install({ time: 0 })
  for (const path of ['/', '/?run=one'])
    for (const [width, height] of [[1920, 1080], [1440, 900], [1280, 720], [844, 390], [768, 1024], [390, 844], [375, 667], [360, 740], [320, 568]] as const) {
      await page.setViewportSize({ width, height })
      await page.clock.resume()
      await page.goto(path)
      await page.clock.runFor(5000)
      // Else it goes on while the test looks, and on a slow computer the panic is over by then.
      await page.clock.pauseAt((await page.evaluate(() => Date.now())) + 1000)
      await page.locator('.crash').click()
      await page.clock.runFor(900)
      const place = await page.locator('.panic').first().evaluate((el) => {
        const face = (el as HTMLElement).offsetParent as HTMLElement
        const long = new DOMMatrixReadOnly(getComputedStyle(el).transform).d
        const top = (el as HTMLElement).offsetTop
        return { top: top / face.offsetHeight, bottom: (top + (el as HTMLElement).offsetHeight * long) / face.offsetHeight, lines: el.textContent!.length }
      })
      expect(place.lines).toBeGreaterThan(10)
      expect.soft(place.top, `${path} at ${width}: top`).toBeGreaterThan(0.2)
      expect.soft(place.bottom, `${path} at ${width}: bottom`).toBeLessThan(0.97)
    }
})

// One server has the whole picture for itself, so the camera stands near it. Standing or fallen it touches no words.
for (const [width, height] of [[1920, 1080], [1440, 900], [1280, 720], [768, 1024], [390, 844], [360, 740]] as const)
  test(`one server fills the height between headline and button at ${width} x ${height}`, async ({ page }) => {
    await page.setViewportSize({ width, height })
    await page.goto('/?run=one')
    await expect(page.locator('html[data-loader="done"]')).toBeAttached({ timeout: 10_000 })
    const box = (of: string) => page.locator(of).evaluate((el) => {
      const { top, bottom, width } = el.getBoundingClientRect()
      return { top, bottom, width }
    })
    const line = await box('h1')
    const button = await box('.crash')
    const number = await box('.number')
    const stands = await box('.first .front')
    await page.locator('.crash').click()
    await expect(page.locator('.server[data-hit]')).toBeAttached()
    // Its two small bounces.
    await page.waitForTimeout(500)
    const fallen = await box('.first .top')
    const space = button.top - line.bottom
    const told = JSON.stringify({ line, number, stands, fallen, button })
    expect(number.top - line.bottom, told).toBeGreaterThanOrEqual(6)
    expect(button.top - fallen.bottom, told).toBeGreaterThanOrEqual(-6)
    expect((fallen.bottom - number.top) / space, told).toBeGreaterThan(0.85)
    expect(stands.width / space, told).toBeGreaterThan(0.33)
  })

test('two fast presses give one replay, and the number never goes back', async ({ page, run }) => {
  const { after } = aroundPause(run('three'))
  await page.goto('/')
  await watch(page)
  await page.evaluate(() => {
    const button = document.querySelector<HTMLElement>('.crash')!
    button.click()
    button.click()
  })
  await page.waitForTimeout(700)
  await page.locator('.crash').click({ force: true })
  await expect(page.locator('.after')).toBeVisible({ timeout: 15_000 })

  const { counts, falls } = await seen(page)
  const numbers = counts.map(([, text]) => digits(text))
  expect(numbers.length).toBeGreaterThan(20)
  expect(numbers.at(-1)).toBeGreaterThan(after)
  expect(numbers).toEqual([...numbers].sort((a, b) => a - b))
  expect(falls).toEqual({ '1': 1, '2': 1, '3': 1 })
})
