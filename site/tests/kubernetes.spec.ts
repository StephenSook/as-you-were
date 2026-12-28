// What a small Kubernetes saw, on /evidence/.
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import type { Watched } from '../src/data/run.ts'
import { expect, recorded, shown, test } from './serve.ts'

test.use({ built: recorded })
test.skip(!!process.env.BASE, 'BASE names one built page, and it is the other one')

test('its proof has the counts with their lines, and the picture of the repository', async ({ page, run }) => {
  const watched = run('kubernetes') as unknown as Watched
  await page.goto('/evidence/#kubernetes')
  await expect(page.locator('#kubernetes h2')).toBeInViewport()
  const counts = [watched.unchanged, watched.went_on, watched.plain.unchanged, watched.plain.went_on]
  const links = page.locator('#kubernetes > p:not(.small) a')
  await expect(links).toHaveText(counts.map((one) => `${shown(one.value)} of ${shown(watched.of.value)}`))
  for (const [i, { kept, path, line }] of counts.entries()) await expect(links.nth(i)).toHaveAttribute('href', new RegExp(`/blob/${kept}/${path}#L${line}$`))
  const picture = page.locator('#kubernetes img')
  for (const [width, name] of [[1440, 'kubernetes.svg'], [390, 'kubernetes-narrow.svg'], [320, 'kubernetes-narrow.svg']] as const) {
    await page.setViewportSize({ width, height: 844 })
    await picture.scrollIntoViewIfNeeded()
    await picture.evaluate((img: HTMLImageElement) => img.decode())
    expect(await picture.evaluate((img: HTMLImageElement) => img.currentSrc.split('/').at(-1))).toBe(name)
    expect(await page.evaluate(() => document.documentElement.scrollWidth), String(width)).toBe(width)
    expect(await (await page.request.get(`/pictures/${name}`)).text()).toBe(readFileSync(join(import.meta.dirname, '..', '..', 'docs', 'pictures', name), 'utf8'))
  }
})
