// What the page gives to someone who does not see it.
import { aroundPause, expect, shown, test } from './serve.ts'

test('a screen reader gets the count before and after the crash once, and not the running number', async ({ page, browser, baseURL, run }) => {
  const { before, after } = aroundPause(run('sample'))
  const sentence = `Count before the crash: ${shown(before)}. First count after: ${shown(after)}.`
  const plain = await browser.newContext({ javaScriptEnabled: false, baseURL })
  for (const view of [page, await plain.newPage()]) {
    await view.goto('/')
    await expect(view.locator('.count')).toHaveAttribute('aria-hidden', 'true')
    const heard = await view.locator('.stage').ariaSnapshot()
    expect(heard).toContain(sentence)
    expect(heard.split(sentence).length - 1).toBe(1)
    // The big number itself is not in what is read out.
    expect(heard).not.toContain((await view.locator('.count').textContent())!.trim() + '\n')
  }
  await plain.close()
})
