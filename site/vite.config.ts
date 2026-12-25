import { execFileSync } from 'node:child_process'
import { existsSync, readFileSync } from 'node:fs'
import { join, relative } from 'node:path'
import { defineConfig, type Plugin } from 'vite'
import { keptIn } from './scripts/build-run.ts'
import { isRun, isSession, type Run, type Session, type Tally } from './src/data/run.ts'
import { evidenceHtml } from './src/evidence/page.ts'
import { roadHtml } from './src/road/road.ts'
import { alsoHtml, stageHtml } from './src/stage/render.ts'

const site = import.meta.dirname
const repository = (JSON.parse(readFileSync(join(site, 'package.json'), 'utf8')) as { repository: string }).repository

const root = join(site, '..')

// The files of virtax that differ from the import, as tests/ours.sh lists them.
function changedInVirtax(): string[] {
  const imported = /^Import commit: `([0-9a-f]{40})`$/m.exec(readFileSync(join(root, 'docs', 'VIRTAX-IMPORT.md'), 'utf8'))?.[1]
  if (!imported) throw new Error('docs/VIRTAX-IMPORT.md does not name the import commit')
  return execFileSync('git', ['diff', '--name-only', imported, '--', 'virtax/'], { cwd: root, encoding: 'utf8' }).split('\n').filter(Boolean)
}

// A file that docs/LIMITS.md links to, or a part of it, at the commit that holds it.
function fromDocs(path: string): string {
  const [, own, part = ''] = /^([^#]*)(#.*)?$/.exec(path)!
  const file = join(root, 'docs', own || 'LIMITS.md')
  const [name, kept] = [relative(root, file).replaceAll('\\', '/'), keptIn(root)(file)]
  if (!kept) throw new Error(`docs/LIMITS.md links to ${name}, and git does not hold it as it is`)
  return `${repository}/blob/${kept}/${name}${part}`
}

// The series in the order of rounds.json, and those of the sample in the order of its own list. The first page shows the first run, and the others have a link with ?run=<id>.
function builtSeries(): (Run | Tally | Session)[] {
  const read = (path: string): unknown => JSON.parse(readFileSync(join(site, path), 'utf8'))
  const there = (id: string): boolean => existsSync(join(site, 'public', 'data', `${id}.json`))
  const inList = (list: string) => Object.keys(read(list) as object).filter(there).map((id) => read(`public/data/${id}.json`) as Run | Tally | Session)
  const recorded = inList('rounds.json')
  const series = recorded.some(({ sample }) => sample) ? inList('tests/rounds/rounds.json') : recorded
  if (!series.some(isRun)) throw new Error('no run in public/data: run "npm run data", or "npm run data:sample" for the sample')
  return series
}

// Writes the stage into the page at build time, so that the page says the same without scripts.
function runPages(): Plugin {
  return {
    name: 'run-pages',
    transformIndexHtml(html) {
      if (!/<!--(stage|evidence)-->/.test(html)) return html
      const series = builtSeries()
      const first = series.find(isRun)!
      const page = html.replace('<html lang="en">', series.some((one) => one.sample) ? '<html lang="en" data-sample>' : '<html lang="en">')
      if (page.includes('<!--evidence-->')) {
        return page.replace('<!--evidence-->', () => evidenceHtml({
          series: series.filter((one): one is Run | Tally => !isSession(one)),
          session: series.find(isSession) ?? null,
          repo: repository,
          limits: readFileSync(join(root, 'docs', 'LIMITS.md'), 'utf8'),
          file: fromDocs,
          changed: changedInVirtax(),
          tryCommand: existsSync(join(root, 'try')) ? `git clone ${repository}.git && cd ${repository.split('/').at(-1)} && ./try` : null,
        }))
      }
      const proof = existsSync(join(site, 'evidence', 'index.html'))
      return page
        .replace('<!--stage-->', () => stageHtml(first, { proof, also: proof ? alsoHtml(series.filter(isRun)) : '' }))
        .replace('<!--road-->', () => roadHtml(first, repository, { proof }))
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
