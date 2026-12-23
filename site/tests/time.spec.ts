// Scrolling is time: over the road the scene shows the run at the time that lies under the reader's eye.
// Every picture that the scroll can show must be a moment of the run, forwards and backwards.
import type { Page } from '@playwright/test'
import type { Run } from '../src/data/run.ts'
import { expect, shown, test } from './serve.ts'

type Look = { count: string; states: string }

const look = (page: Page): Promise<Look> =>
  page.evaluate(() => ({
    count: document.querySelector('.count')!.textContent!,
    states: [...document.querySelectorAll<HTMLElement>('.server')].map((el) => el.dataset.state).join(' '),
  }))

// Scrolls and waits until the page has followed: the ground has not moved for ten frames.
async function to(page: Page, y: number): Promise<void> {
  await page.evaluate(async (place) => {
    const sheet = document.querySelector<HTMLElement>('[data-tilt]')!
    window.scrollTo(0, place)
    for (let still = 0, was = ''; still < 10; was = sheet.style.transform) {
      await new Promise(requestAnimationFrame)
      still = sheet.style.transform === was ? still + 1 : 0
    }
  }, y)
  await page.waitForTimeout(120)
}

// Every moment of the run: the count that the caller had, and what each server was.
function moments(run: Run): Map<string, number> {
  const all = new Map<string, number>()
  const end = Math.max(run.samples.at(-1)![0], run.events.at(-1)!.t_ms)
  for (let t = run.samples[0]![0]; t <= end; t++) {
    const count = run.samples.findLast(([at]) => at <= t)![1]
    const states = Array.from({ length: run.servers }, (_, i) => {
      const step = run.events.findLast((e) => e.server === i + 1 && e.t_ms <= t && ['panic', 'second_linux'].includes(e.step))?.step
      return { panic: 'down', second_linux: 'second' }[step as string] ?? 'running'
    })
    const key = `${shown(count)} | ${states.join(' ')}`
    if (!all.has(key)) all.set(key, t)
  }
  return all
}

test('every place of the scroll shows a moment of the run, later down the road and earlier up the road', async ({ page, run }) => {
  test.slow()
  const all = moments(run('sample'))
  await page.goto('/')
  await expect(page.locator('.crash')).toBeEnabled()
  const [first, last] = await page.evaluate(() => [innerHeight * 0.6, document.documentElement.scrollHeight - innerHeight])
  const places = Array.from({ length: 40 }, (_, i) => first! + ((last! - first!) * i) / 39)
  const times: number[] = []
  const seen: string[] = []
  for (const y of places) {
    await to(page, y)
    const { count, states } = await look(page)
    const key = `${count} | ${states}`
    expect([...all.keys()], `at ${Math.round(y)} px`).toContain(key)
    times.push(all.get(key)!)
    seen.push(key)
  }
  expect(times).toEqual([...times].sort((a, b) => a - b))
  // The count runs, it does not only stand and jump.
  expect(new Set(seen).size).toBeGreaterThan(20)
  expect(seen[0]).toContain('running')
  expect(seen.at(-1)).toContain(shown(run('sample').samples.at(-1)![1]))
  // Back up the road the same places show the same moments.
  for (const i of [36, 28, 20, 14, 8, 3, 0]) {
    await to(page, places[i]!)
    const { count, states } = await look(page)
    expect(`${count} | ${states}`).toBe(seen[i])
  }
})

test('at each stop of the rail the scene has just come to that step, and the memory has not moved', async ({ page, run }) => {
  const data = run('sample')
  await page.goto('/')
  await expect(page.locator('.crash')).toBeEnabled()
  const bars: string[] = []
  for (const link of await page.locator('nav.rail a').all()) {
    const id = (await link.getAttribute('href'))!.slice(1)
    const step = data.events.find((e) => `at-${e.t_ms}-${e.server}-${e.step}` === id)!.step
    const from = Math.max(...data.events.filter((e) => e.step === step).map((e) => e.t_ms))
    const next = Math.min(...data.events.filter((e) => e.t_ms > from).map((e) => e.t_ms), Infinity)
    await page.evaluate((hash) => (document.querySelector(`nav.rail a[href="#${hash}"]`) as HTMLElement).click(), id)
    await page.waitForTimeout(2300)
    const { count } = await look(page)
    const counts = data.samples.filter(([t], i) => t < next && (data.samples[i + 1]?.[0] ?? Infinity) > from).map(([, n]) => shown(n))
    expect(counts, step).toContain(count)
    await expect(page.locator(`.road .step[data-now]`)).toHaveAttribute('data-step', step)
    if (step === 'panic') {
      await expect(page.locator('.server[data-state="down"]')).toHaveCount(data.servers)
      expect(await page.locator('.world').getAttribute('data-ground')).toBe('silent')
      // The fall that has begun goes to its end while the reader reads.
      expect(await page.locator('.server').first().evaluate((el) => (el as HTMLElement).style.getPropertyValue('--fall'))).toBe('1')
    }
    bars.push(JSON.stringify(await page.locator('.server > .bar').evaluateAll((all) => all.map((el) => [el.getBoundingClientRect().x, el.getBoundingClientRect().y].map(Math.round)))))
  }
  expect(new Set(bars).size).toBe(1)
})

test('from the crash to the first answer the count stands, however far one scrolls, and goes on from exactly the next number', async ({ page, run }) => {
  const data = run('sample')
  const at = data.samples.findIndex(([t], i) => i > 0 && t - data.samples[i - 1]![0] === data.pause_ms)
  const [before, after] = [data.samples[at - 1]![1], data.samples[at]![1]]
  await page.goto('/')
  await expect(page.locator('.crash')).toBeEnabled()
  const counts = await page.evaluate(async () => {
    const counts: { count: string; y: number }[] = []
    for (let y = innerHeight * 0.6; y < document.documentElement.scrollHeight - innerHeight; y += 12) {
      window.scrollTo(0, y)
      await new Promise(requestAnimationFrame)
      const count = document.querySelector('.count')!.textContent!
      if (counts.at(-1)?.count !== count) counts.push({ count, y })
    }
    return counts
  })
  const i = counts.findIndex(({ count }) => count === shown(before))
  expect(i).toBeGreaterThan(0)
  expect(counts[i + 1]!.count).toBe(shown(after))
  // The standing number has room: more of the road than one screen of scroll.
  expect(counts[i + 1]!.y - counts[i]!.y).toBeGreaterThan(await page.evaluate(() => innerHeight))
})

test('the button plays the run at the top, the road shows it again from before the crash, and the top gets its own time back', async ({ page, run }) => {
  const data = run('sample')
  await page.goto('/')
  await page.locator('.crash').click()
  await page.waitForTimeout(700)
  // Someone who scrolls away while it plays has seen enough of it.
  await to(page, await page.evaluate(() => innerHeight * 0.56))
  await expect(page.locator('.stage')).toHaveAttribute('data-played', '')
  const early = await look(page)
  expect(early.states).toBe(Array(data.servers).fill('running').join(' '))
  await to(page, 0)
  await page.waitForTimeout(900)
  const top = await look(page)
  expect(top.states).toBe(Array(data.servers).fill('second').join(' '))
  expect(Number(top.count.replaceAll(',', ''))).toBeGreaterThanOrEqual(data.samples.findLast(([t]) => t <= data.events.at(-1)!.t_ms)![1])
})
