import { execFileSync } from 'node:child_process'
import { existsSync, readFileSync, statSync } from 'node:fs'
import { join, relative } from 'node:path'
import { defineConfig, type Plugin } from 'vite'
import { keptIn } from './scripts/build-run.ts'
import { readComeback } from './scripts/rounds.ts'
import { countAlt, shareAlt, size } from './scripts/share.ts'
import { isCounted, isLong, isRun, isSession, isWatched, type Series } from './src/data/run.ts'
import { type HandedIn, handedIn } from './src/data/handed.ts'
import { type Kernel, kernelsIn } from './src/data/kernels.ts'
import { escape } from './src/data/link.ts'
import { kubernetes } from './src/evidence/kubernetes.ts'
import { drawn, still, stillOf } from './src/evidence/moving.ts'
import { evidenceHtml } from './src/evidence/page.ts'
import { type Code, drawing, howHtml } from './src/how/page.ts'
import plan from './live-plan.json' with { type: 'json' }
import * as live from './src/live/words.ts'
import { notesHtml, roadHtml } from './src/road/road.ts'
import { alsoHtml, handedHtml, headline, hundredHtml, kernelHtml, kernelNote, otherHtml, stageHtml } from './src/stage/render.ts'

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

// The line of a function, looked for each time. When it has gone, or stands there twice, the build stops: then the page has to be told anew.
function codeAt({ file, begins }: Code): string {
  const path = join(root, file)
  const lines = readFileSync(path, 'utf8').split('\n').flatMap((text, i) => (text.trimStart().startsWith(begins) ? [i + 1] : []))
  if (lines.length !== 1) throw new Error(`${file} has ${lines.length} lines that begin with "${begins}", and the page that says how it works needs one`)
  return `${inRepository(path, 'the page that says how it works')}#L${lines[0]}`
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

// How the build that is handed in did. Beside a made-up sample no page says it.
function handed(series: Series[]): HandedIn | null {
  if (series.some((one) => one.sample)) return null
  const [facts, readme] = [['results', 'facts.json'], ['README.md']].map((path) => readFileSync(join(root, ...path), 'utf8')) as [string, string]
  return handedIn(JSON.parse(facts) as Parameters<typeof handedIn>[0], readme, (path) => inRepository(join(root, path), 'what the pages say of the build that is handed in'))
}

// Writes the stage into the page at build time, so that the page says the same without scripts.
function runPages(): Plugin {
  return {
    name: 'run-pages',
    transformIndexHtml(html) {
      if (!/<!--(stage|evidence|how)-->/.test(html)) return html
      const series = builtSeries()
      const first = series.find(isRun)!
      const page = html.replace('<html lang="en">', series.some((one) => one.sample) ? '<html lang="en" data-sample>' : '<html lang="en">')
      if (page.includes('<!--evidence-->')) {
        return page.replace('<!--evidence-->', () => evidenceHtml({
          series: series.filter(isCounted),
          handed: handed(series),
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
      if (page.includes('<!--how-->')) {
        return page.replace('<!--how-->', () => howHtml({
          run: first,
          repo: repository,
          lines: first.recovery && !first.sample ? readComeback(join(root, first.folder)).lines : null,
          alt: /<desc id="alt">([^<]+)</.exec(picture(drawing.wide))![1]!,
          at: codeAt,
          page: (path) => inRepository(join(root, path.split('#')[0]!), 'the page that says how it works') + (/#.*/.exec(path)?.[0] ?? ''),
        }))
      }
      const proof = existsSync(join(site, 'evidence', 'index.html'))
      const long = proof ? series.find(isLong) : undefined
      const kernel = proof ? kernelHtml(kernels()) : ''
      return page
        .replace('<!--stage-->', () => stageHtml(first, repository, { proof, kernel, other: proof ? otherHtml(series.filter(isRun)) : '', also: long ? alsoHtml(long, handed(series)) : '', handed: handedHtml(proof ? handed(series) : null) }))
        .replace('<!--road-->', () => roadHtml(first, repository, { proof, notes: proof ? notesHtml(kernelNote, long ? hundredHtml(long, handed(series)) : '') : '' }))
    },
  }
}

// The pictures go out as they are in the repository, so that no second one can differ from them. Beside the moving one goes the same one
// without its movement.
const picture = (name: string): string => readFileSync(join(root, 'docs', 'pictures', name), 'utf8')
const pictureFiles = (): [string, string][] => (['wide', 'narrow'] as const).flatMap((which) => [
  [drawn[which], picture(drawn[which])], [still[which], stillOf(picture(drawn[which]))], [kubernetes[which], picture(kubernetes[which])],
  [drawing[which], picture(drawing[which])],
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

// What a chat shows beside a link to a page: its title, its sentence, and a picture of scripts/share.ts. The page that counts has one of its
// own, because it is about virtual servers and the other picture about a real one.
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
        const [picture, alt] = path === '/count/index.html' ? ['share-count.png', countAlt] : ['share.png', isLong(first) ? shareAlt(first) : headline(first)]
        const long = path === '/index.html' ? `${title}: ${headline(first).replace(/^A /, 'a ')}` : title
        const said: [string, string, string][] = [
          ['property', 'og:type', 'website'],
          ['property', 'og:site_name', 'As You Were'],
          ['property', 'og:url', homepage + path.replace(/^\//, '').replace(/index\.html$/, '')],
          ['property', 'og:title', long],
          ['property', 'og:description', description],
          ['property', 'og:image', homepage + picture],
          ['property', 'og:image:width', String(size.width)],
          ['property', 'og:image:height', String(size.height)],
          ['property', 'og:image:alt', alt],
          ['name', 'twitter:card', 'summary_large_image'],
          ['name', 'twitter:title', long],
          ['name', 'twitter:description', description],
          ['name', 'twitter:image', homepage + picture],
          ['name', 'twitter:image:alt', alt],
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

// The words of the live page stand in one file, and its rows are the crashes of the plan. Both are written into the page here, so that it
// shows the whole plan before any script runs.
function livePage(): Plugin {
  return {
    name: 'live-page',
    transformIndexHtml(html) {
      if (!html.includes('<!--live:rows-->')) return html
      const rows = plan.slots.map((slot) => `            <tr><th scope="row"><time datetime="${slot}">${live.date(Date.parse(slot))}</time></th><td><span>${live.planned}</span><span></span></td></tr>`)
      const said = new Map(Object.entries(live.page).map(([name, words]) => [name, escape(words)]))
        .set('rows', rows.join('\n'))
        .set('plan', escape(inRepository(join(root, plan.plan), 'live/index.html') + '#the-words'))
        .set('changes', escape(inRepository(join(root, plan.plan, '..', 'changes.txt'), 'live/index.html')))
      return html.replace(/<!--live:(\w+)-->/g, (_, name: string) => {
        if (!said.has(name)) throw new Error(`live/index.html asks for "${name}", and src/live/words.ts does not have it`)
        return said.get(name)!
      })
    },
  }
}

export default defineConfig({
  plugins: [runPages(), repositoryPictures(), repositoryFront(), countPage(), livePage(), shared()],
  build: {
    target: 'es2023',
    assetsInlineLimit: 0,
    rollupOptions: { input: [join(site, 'index.html'), join(site, '404.html'), join(site, 'evidence', 'index.html'), join(site, 'how', 'index.html'), join(site, 'count', 'index.html'), join(site, 'live', 'index.html')] },
  },
})
