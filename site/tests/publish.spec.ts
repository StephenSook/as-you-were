import { spawnSync } from 'node:child_process'
import { cpSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { gzipSync } from 'node:zlib'
import type { Run } from '../src/data/run.ts'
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
  await page.goto('/?run=one')
  await expect(page.locator('.stage[data-run="one"] .sample-flag')).toBeVisible()
})

test('the sample build is not for publishing, and a build without any sample is', () => {
  const sample = check(dist)
  expect(sample.status).toBe(1)
  expect(sample.stderr).toContain('index.html was built from sample data')
  expect(sample.stderr).toContain('data/three.json is sample data')

  // The control: the same folder with every trace of the sample taken out passes.
  const clean = mkdtempSync(join(tmpdir(), 'dist-'))
  cpSync(dist, clean, { recursive: true })
  for (const name of readdirSync(join(clean, 'data'))) {
    const file = join(clean, 'data', name)
    writeFileSync(file, readFileSync(file, 'utf8').replaceAll('"sample":true', '"sample":false'))
  }
  for (const name of ['index.html', join('evidence', 'index.html'), join('how', 'index.html')]) {
    const page = join(clean, name)
    writeFileSync(page, readFileSync(page, 'utf8').replaceAll(' data-sample', '').replace(/<p class="sample-flag">[^<]*<\/p>/, ''))
  }
  const good = check(clean)
  expect(good.stderr).toBe('')
  expect(good.status).toBe(0)

  // The round of virtax alone lies inside the file of the run, and it can be a sample too.
  const [file] = [join(clean, 'data', 'three.json')]
  const run = JSON.parse(readFileSync(file, 'utf8')) as Run
  writeFileSync(file, JSON.stringify({ ...run, plain: { ...run.plain, sample: true } }))
  expect(check(clean)).toMatchObject({ status: 1, stderr: expect.stringContaining('data/three.json is sample data') })
  writeFileSync(file, JSON.stringify(run))

  // An address of a computer has no business on the page, in no file of it.
  for (const name of ['index.html', join('data', 'real.json')]) {
    const page = join(clean, name)
    const was = readFileSync(page, 'utf8')
    writeFileSync(page, was.replace('Kernel panic', 'Kernel 203.0.113.7 panic'))
    expect(readFileSync(page, 'utf8'), 'planted').not.toBe(was)
    expect(check(clean).stderr, name).toContain('holds the address of a computer')
    writeFileSync(page, was)
  }

  // The recording of the hundred crashes is there, whole, and the one that the page counts.
  for (const [name, plant, fault] of [
    ['panics.txt', (was: Buffer) => Buffer.from(String(was).replace(' B', ' A')), 'is not the recording'],
    ['asks.txt.gz', () => gzipSync('another'), 'is not the recording'],
    ['listens.txt.gz', (was: Buffer) => was.subarray(0, 1000), 'is not the recording'],
    ['asks.txt.gz', () => null, 'is missing'],
  ] as const) {
    const file = join(clean, 'hundred', name)
    const was = readFileSync(file)
    const planted = plant(was)
    if (planted) writeFileSync(file, planted)
    else rmSync(file)
    expect(check(clean), `${name} ${fault}`).toMatchObject({ status: 1, stderr: expect.stringContaining(`hundred/${name} ${fault}`) })
    writeFileSync(file, was)
  }
  rmSync(join(clean, 'count'), { recursive: true })
  expect(check(clean)).toMatchObject({ status: 1, stderr: 'not for publishing: no page count/\n' })

  // An empty folder is not a pass.
  rmSync(join(clean, 'data'), { recursive: true })
  expect(check(clean).status).toBe(1)
})

test('the build for publishing stops when there are no recorded rounds', () => {
  const results = mkdtempSync(join(tmpdir(), 'results-'))
  const out = mkdtempSync(join(tmpdir(), 'data-'))
  const build = spawnSync(process.execPath, [join(site, 'scripts', 'build-run.ts'), '--results', results, '--out', out], {
    encoding: 'utf8',
  })
  expect(build.status).toBe(1)
  expect(build.stderr).toMatch(/^refused .*not there/)
  expect(readdirSync(out)).toEqual([])
})
