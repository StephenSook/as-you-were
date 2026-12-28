// What the slider says of virtax alone. The two recordings began at different counts, so the larger number is no sign of who did better.
import { panicOf } from '../src/data/window.ts'
import { span } from '../src/stage/render.ts'
import { expect, openAt, recorded, test } from './serve.ts'

test.use({ built: recorded })
test.skip(!!process.env.BASE, 'BASE names one built page, and it is the other one')

for (const id of ['real-hundred', 'three', 'real', 'one'])
  test(`${id}: at no place of the slider does a number stand beside virtax alone, and after its last answer it says so`, async ({ page, run }) => {
    const data = run(id)
    const { lead, to } = span(data)
    await openAt(page, `/?run=${id}`)
    await expect(page.locator('.tape input')).toBeEnabled()
    const places = Array.from({ length: 60 }, (_, i) => Math.round(lead + ((to - lead) * i) / 60))
    const seen = await page.locator('.tape input').evaluate((el: HTMLInputElement, places) => places.map((t) => {
      el.value = String(t)
      el.dispatchEvent(new Event('input', { bubbles: true }))
      return ['.here', '.there'].map((part) => document.querySelector(`.moment ${part}`)!.textContent!)
    }), places)
    const end = data.plain.samples.at(-1)![0] - panicOf(data.plain) + panicOf(data)
    const words = places.map((t) => `virtax alone: ${t > end ? 'no more answers' : 'still answering'}`)
    expect(seen.map(([, there]) => there)).toEqual(words)
    expect(new Set(words).size).toBe(2)
    // The other side has its number at most of these places, so the test looks at the box that it means.
    expect(seen.filter(([here]) => /^(No answer for|Answer) \d/.test(here!))).toHaveLength(places.length)
  })
