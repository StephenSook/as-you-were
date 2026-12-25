// A link can name a run with ?run=<id>. When that run cannot be loaded, the page says so and does not stay dead.
import { expect, test } from './serve.ts'

test('an unknown run is named, and the run of the page plays in its place', async ({ page }) => {
  await page.goto('/?run=no-such-run')
  const notice = page.locator('[role="alert"]')
  await expect(notice).toContainText('no-such-run')
  await expect(notice).toContainText('could not be loaded')
  await expect(page.locator('.stage')).toHaveAttribute('data-run', 'three')
  await expect(page.locator('.crash')).toBeEnabled()
  await page.locator('.crash').click()
  await expect(page.locator('.server[data-state="down"]').first()).toBeVisible()
})

test('a series of which there is only the count is no run', async ({ page }) => {
  await page.goto('/?run=one-of-three')
  await expect(page.locator('[role="alert"]')).toContainText('could not be loaded')
  await expect(page.locator('.stage')).toHaveAttribute('data-run', 'three')
  await expect(page.locator('.crash')).toBeEnabled()
})

test('a run id is shown as text, never as markup', async ({ page }) => {
  await page.goto('/?run=' + encodeURIComponent('<b>bold</b>'))
  const notice = page.locator('[role="alert"]')
  await expect(notice).toContainText('<b>bold</b>')
  await expect(notice.locator('b')).toHaveCount(0)
  await expect(page.locator('.crash')).toBeEnabled()
})

test('when a style sheet cannot be loaded, the page says so', async ({ page }) => {
  await page.route('**/assets/index-*.css', (route) => route.abort())
  await page.goto('/')
  const notice = page.locator('[role="alert"]')
  await expect(notice).toContainText('style sheet')
  await expect(notice.locator('a')).toHaveAttribute('href', './')
  await expect(page.locator('.crash')).toBeDisabled()
})

test('when the page cannot load its own run, it says that the button cannot work', async ({ page }) => {
  await page.route('**/data/*.json', (route) => route.abort())
  await page.goto('/')
  const notice = page.locator('[role="alert"]')
  await expect(notice).toContainText('could not be loaded')
  await expect(notice.locator('a')).toHaveAttribute('href', './')
  await expect(page.locator('.crash')).toBeDisabled()
  await expect(page.locator('.label')).toBeVisible()
})
