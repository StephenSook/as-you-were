import { execFileSync } from 'node:child_process'
import { join } from 'node:path'
import { test } from '@playwright/test'

test('pack the recording of the hundred crashes for the browser', () => {
  execFileSync('python3', [join(import.meta.dirname, '..', 'scripts', 'count-data.py')], { stdio: 'pipe' })
})
