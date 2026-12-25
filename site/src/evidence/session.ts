// An open transaction of psql, with my change and beside it with virtax alone. Each line is one of the file, word for word.
import { escape, lineOf, linesOf } from '../data/link.ts'
import type { Session, Side } from '../data/run.ts'
import { buildOf, plainOf, shown } from '../stage/render.ts'

// The numbers of the process and of the transaction in an answer. They are what a reader has to compare.
const marked = (text: string, names: string[]): string => {
  const [process, transaction] = names.map(escape) as [string, string]
  return escape(text).replace(new RegExp(`^( *)${process}( *\\| *)${transaction}(?= )`), `$1<mark>${process}</mark>$2<mark>${transaction}</mark>`)
}

function sideHtml(side: Side, repo: string, title: string, came: string): string {
  const parts = ['begin', 'before', 'panic', 'after', 'end'] as const
  const part = (name: (typeof parts)[number]): string => {
    const lines = side.lines.filter((line) => line.part === name)
    if (lines.length === 0) return ''
    return `<ol data-part="${name}">
${lines.map((each) => {
  const next = side.lines[side.lines.indexOf(each) + 1]
  const dots = !next || next.line === each.line + 1 ? '' : '\n<li class="dots">...</li>'
  return `<li><a href="${lineOf(repo, side, side.file, each.line)}">${each.t}</a> <code>${marked(each.text, side.names)}</code></li>${dots}`
}).join('\n')}
</ol>`
  }
  return `<figure class="talk">
<figcaption>${title}</figcaption>
${parts.map(part).filter(Boolean).join('\n')}
<p class="came">${came}</p>
</figure>`
}

export function sessionHtml(talk: Session, repo: string): string {
  const { plain, names, went_on, of } = talk
  const often = (side: Side): string => `<a href="${linesOf(repo, side.went_on)}">${shown(side.went_on.value)} of ${shown(side.of.value)}</a>`
  const whole = (side: Side, words: string): string => `<a href="${escape(`${repo}/blob/${side.kept}/${side.folder}/${side.file}`)}">${words}</a>`
  return `<section id="${talk.id}" data-tally="${talk.id}">
<h2>A transaction, open while the server panics</h2>
<p>Postgres runs in a virtax machine on a ${talk.real ? 'real' : 'virtual'} server, and <code>psql</code> talks to it from outside. On the left are the seconds since <code>BEGIN</code>.</p>
<div class="talks">
${sideHtml(talk, repo, `With my change <span class="build">${buildOf(talk)}</span>`, `Process ${names[0]} and transaction ${names[1]} are the same before and after the panic. The transaction commits.`)}
${sideHtml(plain, repo, plainOf(plain), 'The connection is lost, and the transaction with it.')}
</div>
<p>I did this ${shown(of.value)} times on each side. The open sessions of <code>psql</code>, <code>redis-cli</code> and <code>curl</code> went on ${often(talk)} times with my change, and ${often(plain)} times with virtax alone.</p>
<p class="small">Lines are left out at the dots. The line of the panic is from the console of the server. <code>psql</code> prints no prompt to a program, so <code>postgres=#</code> was put before each question. The whole session: ${whole(talk, 'with my change')}, ${whole(plain, 'virtax alone')}.</p>
</section>`
}
