import { defineConfig } from '@playwright/test'

// The pages in one browser. Without a word it is Chromium alone. BROWSERS=all takes Firefox and WebKit too.
const pages = (browserName: 'chromium' | 'firefox' | 'webkit', testIgnore: RegExp[] = []) => ({
  name: browserName,
  testMatch: /.*\.spec\.ts$/,
  testIgnore,
  dependencies: ['build'],
  use: { browserName, viewport: { width: 1440, height: 900 } },
})
// Only Chromium tells how many bytes went over the wire, and when the first paint was. And only there a test can pull the scroll bar.
const alone = /(budget|bar)\.spec\.ts$/

// WebKit for Windows cannot draw in depth: it answers no to (-webkit-transform-3d), so it shows a page that no Safari shows.
// There the tests need the WebKit of a Linux. On it runs "npx playwright run-server --port 3333", and WEBKIT=ws://127.0.0.1:3333/ says so.
const at = process.env.WEBKIT
// Its screenshots are painted without depth, unlike its screen, so the tests that look at a picture are not for it.
const webkit = { ...pages('webkit', [alone]), grepInvert: /@picture/ }
const safari = at ? [{ ...webkit, use: { ...webkit.use, connectOptions: { wsEndpoint: at, exposeNetwork: '<loopback>' } } }] : process.platform === 'win32' ? [] : [webkit]
const others = process.env.BROWSERS === 'all' ? [pages('firefox', [alone]), ...safari] : []
if (process.env.TEST_WORKER_INDEX === undefined)
  for (const name of ['firefox', 'webkit']) if (!others.some((project) => project.name === name)) console.warn(`${name} is NOT tested in this run: see playwright.config.ts`)

export default defineConfig({
  testDir: 'tests',
  fullyParallel: true,
  forbidOnly: true,
  reporter: [['list']],
  projects: [
    { name: 'recording', testMatch: /recording\.setup\.ts$/ },
    { name: 'files', testMatch: /.*\.test\.ts$/, dependencies: ['recording'] },
    // The pages are tested as built, never from the dev server.
    { name: 'build', testMatch: /build\.setup\.ts$/, dependencies: ['recording'] },
    pages('chromium'),
    ...others,
  ],
})
