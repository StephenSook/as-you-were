import { spawnSync } from 'node:child_process'
import { cpSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { dist, expect, test } from './serve.ts'

const site = join(import.meta.dirname, '..')
const check = (dir: string) =>
  spawnSync(process.execPath, [join(site, 'scripts', 'publish-check.ts'), dir], { encoding: 'utf8' })

test('a page built from the sample says so in large letters', async ({ page }) => {
  await page.goto('/')
  const flag = page.locator('.sample-flag')
  await expect(flag).toHaveText('Sample data. Not a run.')
  const size = await flag.evaluate((el) => parseFloat(getComputedStyle(el).fontSize))
  const body = await page.locator('.label').evaluate((el) => parseFloat(getComputedStyle(el).fontSize))
  expect(size).toBeGreaterThanOrEqual(4 * body)
  await page.goto('/?run=sample-one')
  await expect(page.locator('.stage[data-run="sample-one"] .sample-flag')).toBeVisible()
})

test('the sample build is not for publishing, and a build without any sample is', () => {
  const sample = check(dist)
  expect(sample.status).toBe(1)
  expect(sample.stderr).toContain('index.html was built from sample data')
  expect(sample.stderr).toContain('data/sample.json is sample data')

  // The control: the same folder with every trace of the sample taken out passes.
  const clean = mkdtempSync(join(tmpdir(), 'dist-'))
  cpSync(dist, clean, { recursive: true })
  for (const name of readdirSync(join(clean, 'data'))) {
    const file = join(clean, 'data', name)
    writeFileSync(file, readFileSync(file, 'utf8').replaceAll('"sample":true', '"sample":false'))
  }
  for (const name of ['index.html', join('evidence', 'index.html')]) {
    const page = join(clean, name)
    writeFileSync(page, readFileSync(page, 'utf8').replaceAll(' data-sample', '').replace(/<p class="sample-flag">[^<]*<\/p>/, ''))
  }
  const good = check(clean)
  expect(good.stderr).toBe('')
  expect(good.status).toBe(0)

  // An empty folder is not a pass.
  rmSync(join(clean, 'data'), { recursive: true })
  expect(check(clean).status).toBe(1)
})

test('the build for publishing stops when only the sample exists', () => {
  const results = mkdtempSync(join(tmpdir(), 'results-'))
  const out = mkdtempSync(join(tmpdir(), 'data-'))
  const build = spawnSync(process.execPath, [join(site, 'scripts', 'build-run.ts'), '--results', results, '--out', out], {
    encoding: 'utf8',
  })
  expect(build.status).toBe(1)
  expect(build.stderr).toMatch(/no run/)
  expect(readdirSync(out)).toEqual([])
})
