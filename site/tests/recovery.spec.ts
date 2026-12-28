import { panicOf } from '../src/data/window.ts'
import { words } from '../src/stage/recovery.ts'
import { span } from '../src/stage/render.ts'
import { expect, openAt, recorded, shown, test } from './serve.ts'

test.use({ built: recorded })
test.skip(!!process.env.BASE, 'The recorded rounds have their own build')

for (const reducedMotion of ['reduce', 'no-preference'] as const)
  test(`the real server shows and announces the steps once with motion set to ${reducedMotion}`, async ({ page, run }) => {
    const data = run('real')
    const [start, end] = data.silences.find(([a, b]) => b - a === data.pause_ms)!
    const { from, to } = span(data)
    await page.emulateMedia({ reducedMotion })
    if (reducedMotion === 'reduce') await page.setViewportSize({ width: 390, height: 844 })
    await openAt(page, '/?run=real')
    const beam = page.locator('.recovery')
    await expect(beam).toBeHidden()
    for (let i = 0; i < 3 && !(await page.locator('.crash').evaluate((el) => el === document.activeElement)); i++) await page.keyboard.press('Tab')
    await expect(page.locator('.crash')).toBeFocused()
    await page.keyboard.press('Enter')
    await page.clock.fastForward(start - from - 1)
    await expect(beam).toBeHidden()
    const half = Math.floor(data.pause_ms / 2)
    await page.clock.fastForward(half + 1)
    await expect(beam).toBeVisible()
    await expect(beam).toContainText('Drives return')
    // The count of answers stands right above it, so this number says what it is.
    const waited = beam.locator('.wait')
    await expect(waited).toHaveText(/^silent for [\d,]+ ms$/)
    expect(Math.abs(Number((await waited.textContent())!.replace(/\D/g, '')) - half)).toBeLessThanOrEqual(1)
    const during = await beam.boundingBox()
    await page.clock.runFor(data.pause_ms - half - 1)
    await expect(beam).toContainText('Answer on its way')
    await page.clock.runFor(32)
    await expect(beam).toContainText(`Answered after ${shown(end - start)} ms`)
    const log = page.getByRole('log')
    await expect(log).toHaveAttribute('aria-live', 'polite')
    const steps = await log.locator('[data-part]').allTextContents()
    expect(steps).toHaveLength(data.recovery!.length)
    expect(new Set(steps).size).toBe(steps.length)
    expect(steps).toContain('Drives return')
    // Measure on the face of the beam. The screen rectangles of its sloping pieces overlap.
    const widths = await beam.locator('.strip > *').evaluateAll((parts) => parts.map((part) => parseFloat(getComputedStyle(part).width)))
    const total = widths.reduce((a, b) => a + b)
    expect(total).toBeGreaterThan(0)
    expect(widths).toHaveLength(steps.length)
    data.recovery!.forEach(({ min_ms, max_ms }, i) => {
      expect(Math.abs(widths[i]! - total * (min_ms + max_ms) / 2 / data.pause_ms)).toBeLessThan(1)
    })
    await page.keyboard.press('Shift+Tab')
    await expect(beam).toBeFocused()
    await page.clock.fastForward(to - end + 1000)
    await expect(page.locator('.after')).toBeVisible()
    expect(await beam.boundingBox()).toEqual(during)
    for (const [i, step] of steps.entries()) {
      await page.keyboard.press('ArrowRight')
      const { min_ms, max_ms } = data.recovery![i]!
      await expect(beam.locator('.part')).toHaveText(`${step}: ${min_ms === max_ms ? min_ms : `${min_ms} to ${max_ms}`} ms`)
      await expect(waited).toBeEmpty()
      expect(await beam.boundingBox()).toEqual(during)
    }
    await page.keyboard.press('Escape')
    await expect(beam).toContainText(`Answered after ${shown(data.pause_ms)} ms`)
    await beam.click()
    await expect(beam).toContainText(steps[0]!)
    await expect(log.locator('[data-part]')).toHaveCount(steps.length)
  })

// The machine still answered for a moment after the panic: the processor that writes its lines stops the others only afterwards.
// So the crash is over or under way when the silence begins, and its first part cannot say how long the crash took.
test('no step of the silence is called the crash, which had come before it', ({ run }) => {
  for (const id of ['real', 'real-hundred']) {
    const data = run(id)
    const [start] = data.silences.find(([a, b]) => b - a === data.pause_ms)!
    expect(panicOf(data), id).toBeLessThan(start)
    for (const { step } of data.recovery!) expect(words[step], `${id}, ${step}`).not.toMatch(/crash|panic/i)
  }
})

for (const [width, height] of [[360, 740], [390, 844], [768, 1024], [1024, 768], [1440, 900]] as const)
  test(`the words on the beam have room at ${width} x ${height}`, async ({ page, run }) => {
    const data = run('real')
    const [start] = data.silences.find(([a, b]) => b - a === data.pause_ms)!
    const beam = page.locator('.recovery')
    // The beam lies in space, so its own sizes count and not the ones on the screen.
    const spare = () => beam.evaluate((el) => {
      const part = el.querySelector<HTMLElement>('.part')!
      return el.clientWidth - parseFloat(getComputedStyle(el).paddingRight) - part.offsetLeft - part.offsetWidth
    })
    await page.setViewportSize({ width, height })
    await openAt(page, '/?run=real')
    await page.locator('.crash').click()
    await page.clock.runFor(start - span(data).from)
    // Every 50 ms sees each step that lasts for more than three pictures.
    const seen = new Set<string>()
    for (let ms = 50; ms < data.pause_ms; ms += 50) {
      await page.clock.runFor(50)
      const words = (await beam.textContent())!.trim()
      expect(words).toMatch(/^silent for/)
      expect(await spare(), words).toBeGreaterThanOrEqual(-1)
      seen.add(words.replace(/^.* ms/, ''))
    }
    expect(seen.size).toBeGreaterThanOrEqual(data.recovery!.filter(({ min_ms }) => min_ms > 50).length)
    await page.clock.runFor(200)
    for (let i = 0; i <= data.recovery!.length; i++) {
      expect(await spare(), (await beam.textContent())!).toBeGreaterThanOrEqual(-1)
      await beam.press('ArrowRight')
    }
  })

test('virtual servers have no breakdown of the silence', async ({ page }) => {
  for (const path of ['/?run=three', '/?run=one']) {
    await page.goto(path)
    await expect(page.locator('.crash')).toBeEnabled()
    await expect(page.locator('.recovery')).toHaveCount(0)
  }
})
