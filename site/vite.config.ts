import { existsSync, readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { defineConfig, type Plugin } from 'vite'
import type { Run } from './src/data/run.ts'
import { roadHtml } from './src/road/road.ts'
import { stageHtml } from './src/stage/render.ts'

const site = import.meta.dirname
const repository = (JSON.parse(readFileSync(join(site, 'package.json'), 'utf8')) as { repository: string }).repository

// The run that the first page shows: a real one before a sample, then the one with the most servers, then the newest.
function firstRun(): Run {
  const dir = join(site, 'public', 'data')
  const runs = (existsSync(dir) ? readdirSync(dir) : [])
    .filter((name) => name.endsWith('.json') && name !== 'facts.json')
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
      if (!html.includes('<!--stage-->')) return html
      const run = firstRun()
      const proof = existsSync(join(site, 'evidence', 'index.html'))
      return html
        .replace('<html lang="en">', run.sample ? '<html lang="en" data-sample>' : '<html lang="en">')
        .replace('<!--stage-->', stageHtml(run, { proof }))
        .replace('<!--road-->', roadHtml(run, repository))
    },
  }
}

export default defineConfig({
  plugins: [runPages()],
  build: {
    target: 'es2023',
    assetsInlineLimit: 0,
    rollupOptions: { input: [join(site, 'index.html'), join(site, '404.html')] },
  },
})
