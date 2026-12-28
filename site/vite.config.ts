import { execFileSync } from 'node:child_process'
import { existsSync, readFileSync, statSync } from 'node:fs'
import { join, relative } from 'node:path'
import { defineConfig, type Plugin } from 'vite'
import { keptIn } from './scripts/build-run.ts'
import { shareAlt, size } from './scripts/share.ts'
import { isCounted, isLong, isRun, isSession, isWatched, type Series } from './src/data/run.ts'
import { type Kernel, kernelsIn } from './src/data/kernels.ts'
import { escape } from './src/data/link.ts'
import { kubernetes } from './src/evidence/kubernetes.ts'
import { drawn, still, stillOf } from './src/evidence/moving.ts'
import { evidenceHtml } from './src/evidence/page.ts'
import { notesHtml, roadHtml } from './src/road/road.ts'
import { alsoHtml, headline, hundredHtml, kernelHtml, kernelNote, otherHtml, stageHtml } from './src/stage/render.ts'

const site = import.meta.dirname
const { repository, homepage } = JSON.parse(readFileSync(join(site, 'package.json'), 'utf8')) as { repository: string; homepage: string }

const root = join(site, '..')

// The files of virtax that differ from the import, as tests/ours.sh lists them.
function changedInVirtax(): string[] {
  const imported = /^Import commit: `([0-9a-f]{40})`$/m.exec(readFileSync(join(root, 'docs', 'VIRTAX-IMPORT.md'), 'utf8'))?.[1]
  if (!imported) throw new Error('docs/VIRTAX-IMPORT.md does not name the import commit')
  return execFileSync('git', ['diff', '--name-only', imported, '--', 'virtax/'], { cwd: root, encoding: 'utf8' }).split('\n').filter(Boolean)
}

// A file or a folder of the repository, at the commit that holds it as it is here.
function inRepository(file: string, from: string): string {
  const [name, kept] = [relative(root, file).replaceAll('\\', '/'), keptIn(root)(file)]
  if (!kept) throw new Error(`${from} links to ${name}, and git does not hold it as it is`)
  return `${repository}/${statSync(file).isDirectory() ? 'tree' : 'blob'}/${kept}/${name}`
}

// The builds of the kernel on which machines are protected, each with the line that says so.
function kernels(): (Kernel & { href: string })[] {
  const file = join(root, 'raise', 'state', 'src', 'kernels.rs')
  return kernelsIn(readFileSync(file, 'utf8')).map((one) => ({ ...one, href: `${inRepository(file, 'the page of proof')}#L${one.line}` }))
}

// A file that docs/LIMITS.md links to, or a part of it.
function fromDocs(path: string): string {
  const [, own, part = ''] = /^([^#]*)(#.*)?$/.exec(path)!
  return inRepository(join(root, 'docs', own || 'LIMITS.md'), 'docs/LIMITS.md') + part
}

// The series in the order of rounds.json, and those of the sample in the order of its own list. The first page shows the first run, and the others have a link with ?run=<id>.
function builtSeries(): Series[] {
  const read = (path: string): unknown => JSON.parse(readFileSync(join(site, path), 'utf8'))
  const there = (id: string): boolean => existsSync(join(site, 'public', 'data', `${id}.json`))
  const inList = (list: string) => Object.keys(read(list) as object).filter(there).map((id) => read(`public/data/${id}.json`) as Series)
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
          series: series.filter(isCounted),
          session: series.find(isSession) ?? null,
          watched: series.find(isWatched) ?? null,
          repo: repository,
          limits: readFileSync(join(root, 'docs', 'LIMITS.md'), 'utf8'),
          file: fromDocs,
          kernels: kernels(),
          moving: { wide: picture(drawn.wide), narrow: picture(drawn.narrow) },
          kubernetes: { wide: picture(kubernetes.wide), narrow: picture(kubernetes.narrow) },
          changed: changedInVirtax(),
          tryCommand: existsSync(join(root, 'try')) ? `git clone ${repository}.git && cd ${repository.split('/').at(-1)} && ./try` : null,
        }))
      }
      const proof = existsSync(join(site, 'evidence', 'index.html'))
      const long = proof ? series.find(isLong) : undefined
      const kernel = proof ? kernelHtml(kernels()) : ''
      return page
        .replace('<!--stage-->', () => stageHtml(first, repository, { proof, kernel, other: proof ? otherHtml(series.filter(isRun)) : '', also: long ? alsoHtml(long) : '' }))
        .replace('<!--road-->', () => roadHtml(first, repository, { proof, notes: proof ? notesHtml(kernelNote, long ? hundredHtml(long) : '') : '' }))
    },
  }
}

// The pictures go out as they are in the repository, so that no second one can differ from them. Beside the moving one goes the same one
// without its movement.
const picture = (name: string): string => readFileSync(join(root, 'docs', 'pictures', name), 'utf8')
const pictureFiles = (): [string, string][] => (['wide', 'narrow'] as const).flatMap((which) => [
  [drawn[which], picture(drawn[which])], [still[which], stillOf(picture(drawn[which]))], [kubernetes[which], picture(kubernetes[which])],
])

function repositoryPictures(): Plugin {
  return {
    name: 'repository-pictures',
    configureServer({ middlewares }) {
      middlewares.use((request, response, next) => {
        const [, source] = pictureFiles().find(([name]) => request.url?.endsWith(`/pictures/${name}`)) ?? []
        if (!source) return next()
        response.setHeader('Content-Type', 'image/svg+xml')
        response.end(source)
      })
    },
    generateBundle() {
      for (const [name, source] of pictureFiles()) this.emitFile({ type: 'asset', fileName: `pictures/${name}`, source })
    },
  }
}

// What a chat shows beside a link to a page: its title, its sentence, and the picture of scripts/share.ts, which is the same for all.
// Such a program follows no address that begins in the page, so each is whole.
function shared(): Plugin {
  return {
    name: 'shared',
    transformIndexHtml: {
      // The words of the page are there by then.
      order: 'post',
      handler(html, { path }) {
        const [title, description] = [/<title>([^<]*)<\/title>/, /<meta\s+name="description"\s+content="([^"]*)"/].map((words) => words.exec(html)?.[1])
        // The page for an unknown address has no sentence, and nobody sends a link to it.
        if (!title || !description) return
        const first = builtSeries().find(isRun)!
        const said: [string, string, string][] = [
          ['property', 'og:type', 'website'],
          ['property', 'og:site_name', 'As You Were'],
          ['property', 'og:url', homepage + path.replace(/^\//, '').replace(/index\.html$/, '')],
          ['property', 'og:title', path === '/index.html' ? `${title}: ${headline(first).replace(/^A /, 'a ')}` : title],
          ['property', 'og:description', description],
          ['property', 'og:image', `${homepage}share.png`],
          ['property', 'og:image:width', String(size.width)],
          ['property', 'og:image:height', String(size.height)],
          ...(isLong(first) ? [['property', 'og:image:alt', escape(shareAlt(first))] as [string, string, string]] : []),
          ['name', 'twitter:card', 'summary_large_image'],
        ]
        return said.map(([kind, name, content]) => ({ tag: 'meta', attrs: { [kind]: name, content }, injectTo: 'head' }))
      },
    },
  }
}

// The pages that are written by hand name the front of the repository in this way.
function repositoryFront(): Plugin {
  return { name: 'repository-front', transformIndexHtml: (html) => html.replaceAll('"{repository}"', `"${escape(repository)}"`) }
}

// Tells the page that counts the hundred crashes how much it loads, and where its links to the repository lead.
function countPage(): Plugin {
  return {
    name: 'count-page',
    transformIndexHtml(html) {
      if (!html.includes('<!--megabytes-->')) return html
      const files = ['asks.txt.gz', 'listens.txt.gz', 'panics.txt'].map((name) => join(site, 'public', 'hundred', name))
      if (!files.every((file) => existsSync(file))) throw new Error('no recording in public/hundred: run "npm run data:hundred"')
      const bytes = files.reduce((sum, file) => sum + statSync(file).size, 0)
      return html
        // The marks for tests/claims.py are for who writes the page.
        .replace(/ *<!-- fact: [^>]*-->/g, '')
        .replace('<!--megabytes-->', (bytes / 1e6).toFixed(2))
        .replace(/"\{repository\}\/([^"]+)"/g, (_, path: string) => `"${escape(inRepository(join(root, path), 'count/index.html'))}"`)
    },
  }
}

export default defineConfig({
  plugins: [runPages(), repositoryPictures(), repositoryFront(), countPage(), shared()],
  build: {
    target: 'es2023',
    assetsInlineLimit: 0,
    rollupOptions: { input: [join(site, 'index.html'), join(site, '404.html'), join(site, 'evidence', 'index.html'), join(site, 'count', 'index.html')] },
  },
})
