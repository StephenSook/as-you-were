import { execFileSync } from 'node:child_process'
import { join } from 'node:path'
import { test } from '@playwright/test'
import { folder, inFolder } from './serve.ts'

const site = join(import.meta.dirname, '..')

test('build the page from the recorded rounds, and from the sample', () => {
  if (process.env.BASE) return
  const node = (...args: string[]) => execFileSync(process.execPath, args, { cwd: site, stdio: 'pipe' })
  node('scripts/tokens.ts', '--check')
  // tests/recording.setup.ts has packed the recording of the hundred crashes.
  // The sample comes last, so that the page of a developer says that it is one.
  node('scripts/build-run.ts')
  node('node_modules/vite/bin/vite.js', 'build', '--outDir', 'dist-recorded')
  // As .github/workflows/pages.yml builds it, for a host that has the site in a folder.
  node('node_modules/vite/bin/vite.js', 'build', '--outDir', inFolder, '--base', folder)
  node('scripts/build-run.ts', '--sample')
  node('node_modules/vite/bin/vite.js', 'build')
})
