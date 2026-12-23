import { execFileSync } from 'node:child_process'
import { join } from 'node:path'
import { test } from '@playwright/test'

const site = join(import.meta.dirname, '..')

test('build the page from the sample run', () => {
  if (process.env.BASE) return
  const node = (...args: string[]) => execFileSync(process.execPath, args, { cwd: site, stdio: 'pipe' })
  node('scripts/tokens.ts', '--check')
  node('scripts/build-run.ts', '--sample')
  node('node_modules/vite/bin/vite.js', 'build')
})
