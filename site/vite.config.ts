import { execFileSync } from 'node:child_process'
import { existsSync, readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { defineConfig, type Plugin } from 'vite'
import type { Controls, Facts, Run } from './src/data/run.ts'
import { evidenceHtml } from './src/evidence/page.ts'
import { roadHtml } from './src/road/road.ts'
import { stageHtml } from './src/stage/render.ts'

const site = import.meta.dirname
const repository = (JSON.parse(readFileSync(join(site, 'package.json'), 'utf8')) as { repository: string }).repository

const root = join(site, '..')

// The files of virtax that differ from the import, as tests/ours.sh lists them.
function changedInVirtax(): string[] {
  const imported = /^Import commit: `([0-9a-f]{40})`$/m.exec(readFileSync(join(root, 'docs', 'VIRTAX-IMPORT.md'), 'utf8'))?.[1]
  if (!imported) throw new Error('docs/VIRTAX-IMPORT.md does not name the import commit')
  return execFileSync('git', ['diff', '--name-only', imported, '--', 'virtax/'], { cwd: root, encoding: 'utf8' }).split('\n').filter(Boolean)
}

// The run that the first page shows: a real one before a sample, then the one with the most servers, then the newest.
function firstRun(): Run {
  const dir = join(site, 'public', 'data')
  const runs = (existsSync(dir) ? readdirSync(dir) : [])
    .filter((name) => name.endsWith('.json') && name !== 'facts.json' && name !== 'controls.json')
    .map((name) => JSON.parse(readFileSync(join(dir, name), 'utf8')) as Run)
    .sort((a, b) => Number(a.sample) - Number(b.sample) || b.servers - a.servers || b.date_utc.localeCompare(a.date_utc))
  if (!runs[0]) throw new Error('no run in public/data: run "npm run data", or "npm run data:sample" for the sample')
  return runs[0]
}

// Writes the stage into the page at build time, so that the page says the same without scripts.
function runPages(): Plugin {
  return {
    name: 'run-pages',
    transformIndexHtml(html) {
      if (html.includes('<!--evidence-->')) {
        const run = firstRun()
        const read = (name: string): unknown => JSON.parse(readFileSync(join(site, 'public', 'data', name), 'utf8'))
        const facts = read('facts.json') as Facts
        return html
          .replace('<html lang="en">', run.sample ? '<html lang="en" data-sample>' : '<html lang="en">')
          .replace('<!--evidence-->', evidenceHtml({
            run,
            control: (read('controls.json') as Controls)[facts['control-plain']?.run ?? ''] ?? null,
            facts,
            repo: repository,
            limits: readFileSync(join(root, 'docs', 'LIMITS.md'), 'utf8'),
            changed: changedInVirtax(),
            tryCommand: existsSync(join(root, 'try')) ? './try' : null,
          }))
      }
      if (!html.includes('<!--stage-->')) return html
      const run = firstRun()
      const proof = existsSync(join(site, 'evidence', 'index.html'))
      return html
        .replace('<html lang="en">', run.sample ? '<html lang="en" data-sample>' : '<html lang="en">')
        .replace('<!--stage-->', stageHtml(run, { proof }))
        .replace('<!--road-->', roadHtml(run, repository, { proof }))
    },
  }
}

export default defineConfig({
  plugins: [runPages()],
  build: {
    target: 'es2023',
    assetsInlineLimit: 0,
    rollupOptions: { input: [join(site, 'index.html'), join(site, '404.html'), join(site, 'evidence', 'index.html')] },
  },
})
