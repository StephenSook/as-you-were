import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: 'tests',
  fullyParallel: true,
  forbidOnly: true,
  reporter: [['list']],
  projects: [
    { name: 'files', testMatch: /.*\.test\.ts$/ },
    // The pages are tested as built, never from the dev server.
    { name: 'build', testMatch: /build\.setup\.ts$/ },
    {
      name: 'pages',
      testMatch: /.*\.spec\.ts$/,
      dependencies: ['build'],
      use: { viewport: { width: 1440, height: 900 } },
    },
  ],
})
