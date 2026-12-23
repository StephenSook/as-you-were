// The evidence page as HTML text, written by the build.
import type { Control, Facts, Run } from '../data/run.ts'
import { chartHtml } from './chart.ts'
import { factsHtml } from './table.ts'

const escape = (text: string): string =>
  text.replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]!)

// The words of a line: a link to a page and a piece of code keep what they are.
const words = (text: string): string =>
  escape(text).split(/(`[^`]+`)/).map((piece) => piece.length > 2 && piece.startsWith('`')
    ? `<code>${piece.slice(1, -1)}</code>`
    : piece.replace(/\[([^\]]+)\]\((https:\/\/[^\s)]+)\)/g, '<a href="$2">$1</a>')).join('')

// A small part of Markdown, enough for the page of limits: headings, lists and paragraphs. A comment is for who writes the file.
export function plainHtml(markdown: string): string {
  const out: string[] = []
  let list = false
  for (const block of markdown.replace(/ *<!--[^]*?-->/g, '').split(/\n{2,}/)) {
    const lines = block.split('\n').filter((line) => line.trim() !== '')
    if (lines.length === 0) continue
    const items = lines.every((line) => /^[-*] /.test(line))
    if (!items && list) out.push('</ul>')
    if (items && !list) out.push('<ul>')
    list = items
    if (items) out.push(...lines.map((line) => `<li>${words(line.slice(2))}</li>`))
    // The page has its own heading above this text.
    else if (lines[0]!.startsWith('# ')) continue
    else if (lines[0]!.startsWith('#')) out.push(`<h3>${words(lines[0]!.replace(/^#+ /, ''))}</h3>`)
    else out.push(`<p>${words(lines.join(' '))}</p>`)
  }
  if (list) out.push('</ul>')
  return out.join('\n')
}

export type Evidence = {
  run: Run
  // The same crash on virtax without my part, when it is recorded.
  control: Control | null
  facts: Facts
  repo: string
  // docs/LIMITS.md as it is in the repository.
  limits: string
  // The files of virtax that differ from the import.
  changed: string[]
  // The command for a visitor's own computer, when it exists.
  tryCommand: string | null
}

export function evidenceHtml(e: Evidence): string {
  const changed = e.changed.length === 0
    ? '<p>No file of virtax is changed yet.</p>'
    : `<ul class="files">\n${e.changed.map((file) => `<li><code>${escape(file)}</code></li>`).join('\n')}\n</ul>`
  return `<main class="evidence"${e.run.sample ? ' data-sample' : ''}>
${e.run.sample ? '<p class="sample-flag">Sample data. Not a run.</p>' : ''}
<p class="name"><a href="../">As You Were</a></p>
<h1>The proof</h1>
<p class="lead">Each number on this page is a link. It leads to the line of the raw file that holds the number.</p>

<section>
<h2>Runs and controls</h2>
<p>A control is the same run with one part left out. It must fail. If it did not, the run would prove nothing.</p>
${factsHtml(e.facts, e.repo)}
</section>

<section>
<h2>One round</h2>
${chartHtml(e.run, e.repo)}
${e.control ? chartHtml(e.control, e.repo, e.run) : ''}
</section>

<section>
<h2>Limits</h2>
${plainHtml(e.limits)}
</section>

<section>
<h2>Earlier work</h2>
<p>A second kernel that takes over from a crashed one is not my idea: Otherworld (2010), ReHype (2011), Kmorph (2025).</p>
</section>

<section>
<h2>What I changed in virtax</h2>
${changed}
</section>
${e.tryCommand ? `\n<section>\n<h2>Run it yourself</h2>\n<pre><code>${escape(e.tryCommand)}</code></pre>\n</section>` : ''}
</main>`
}
