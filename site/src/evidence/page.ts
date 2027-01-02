// The evidence page as HTML text, written by the build.
import { type Kernel, kernelLimit } from '../data/kernels.ts'
import { escape, lineOf, linesOf } from '../data/link.ts'
import type { HandedIn } from '../data/handed.ts'
import { buildIn, releaseIn } from '../data/release.ts'
import { type Control, isLong, isRun, type Run, type Said, type Session, type Tally, type Watched } from '../data/run.ts'
import { apart, buildOf, crashOf, dayOf, fourth, label, mark, near, plainOf, shown, wentOn } from '../stage/render.ts'
import { kubernetesHtml } from './kubernetes.ts'
import { loadsHtml } from './loads.ts'
import { movingHtml, type Pictures } from './moving.ts'
import { roundHtml } from './round.ts'
import { sessionHtml } from './session.ts'
import { buildsIn, countsHtml, rowOf } from './table.ts'

// Where a link from docs/ to another file of the repository leads.
type FileLink = (path: string) => string

// The words of a line: a link to a page or a file, a piece of code and strong words keep what they are.
function words(text: string, file?: FileLink): string {
  // Code says what it says, also in the words of a link.
  const code: string[] = []
  return escape(text).replace(/`([^`]+)`/g, (_, said: string) => `\0${code.push(`<code>${said}</code>`) - 1}\0`)
    .replace(/\[([^\]]+)\]\((https:\/\/[^\s)]+|[^\s():]+)\)/g, (all, said: string, to: string) =>
      to.startsWith('https://') ? `<a href="${to}">${said}</a>` : file ? `<a href="${file(to)}">${said}</a>` : all)
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/\0(\d+)\0/g, (_, n: string) => code[Number(n)]!)
}

// A small part of Markdown, enough for the page of limits: headings, lists in lists, tables and paragraphs. A comment is for who
// writes the file.
export const plainHtml = (markdown: string, file?: FileLink): string => blocks(markdown.replace(/ *<!--[^]*?-->/g, '').split(/\r?\n/), file).join('\n')

function blocks(lines: string[], file?: FileLink): string[] {
  const [item, row, head, empty] = [/^[-*] /, /^\|/, /^#+ /, /^\s*$/]
  const out: string[] = []
  for (let i = 0; i < lines.length; ) {
    const from = i
    // The lines that belong to the one at `from`.
    const all = (more: (line: string) => boolean): string[] => {
      do i += 1
      while (i < lines.length && more(lines[i]!))
      return lines.slice(from, i)
    }
    const first = lines[from]!
    if (empty.test(first)) i += 1
    // The page has its own heading above this text.
    else if (first.startsWith('# ')) i += 1
    else if (head.test(first)) out.push(`<h3>${words(all(() => false)[0]!.replace(head, ''), file)}</h3>`)
    else if (item.test(first)) {
      // What stands further in belongs to the item over it.
      const items: string[][] = []
      for (const line of all((one) => item.test(one) || empty.test(one) || one.startsWith('  '))) {
        if (item.test(line)) items.push([line.slice(2)])
        else items.at(-1)!.push(line.slice(2))
      }
      out.push('<ul>', ...items.map((own) => `<li>${blocks(own, file).join('\n').replace(/^<p>(.*)<\/p>/, '$1')}</li>`), '</ul>')
    } else if (row.test(first)) {
      const [names, , ...rows] = all((one) => row.test(one)).map((line) => line.trim().slice(1, -1).split('|').map((cell) => words(cell.trim(), file)))
      out.push(
        `<table>\n<thead><tr>${names!.map((name) => `<th scope="col">${name}</th>`).join('')}</tr></thead>`,
        `<tbody>\n${rows.map(([name, ...cells]) => `<tr><th scope="row">${name}</th>${cells.map((cell, n) => `<td data-head="${names![n + 1]}">${cell}</td>`).join('')}</tr>`).join('\n')}\n</tbody>\n</table>`,
      )
    } else out.push(`<p>${words(all((one) => ![item, row, head, empty].some((other) => other.test(one))).map((line) => line.trim()).join(' '), file)}</p>`)
  }
  return out
}

export type Evidence = {
  series: (Run | Tally)[]
  // How the build that is handed in did. The sample has none.
  handed?: HandedIn | null
  // The open transaction, when one is recorded.
  session: Session | null
  repo: string
  // docs/LIMITS.md as it is in the repository, and where its links to other files lead.
  limits: string
  file: FileLink
  // The builds of the kernel on which machines are protected, and the lines that say so.
  kernels: (Kernel & { href: string })[]
  // What a Kubernetes saw, when that is recorded.
  watched: Watched | null
  // The moving picture of the real server, and the one of Kubernetes, both files of each.
  moving: Pictures
  kubernetes: Pictures
  // The files of virtax that differ from the import.
  changed: string[]
  // The command for a visitor's own computer, when it exists.
  tryCommand: string | null
}

// Its own words, so that nobody takes the lost writes for a fault. docs/CLUSTER-TEST.md has the same sentence.
const design = '"<a href="https://docs.virtax.dev/concepts/disks">A worker that fails without warning loses what it hadn\'t pushed, at most 2 GiB per disk.</a>"'

// Nor for the lost machines.
const failed = 'virtax\'s page on <a href="https://docs.virtax.dev/setup/worker-failure">a failed worker</a> says: "Its machines can\'t be started on another worker, so you bring the worker back, and it starts its machines again."'

// The limits that a reader has to know before anything else, each in the words with which its paragraph begins in docs/LIMITS.md.
export const firstLimits = (markdown: string): string[] =>
  [...(/^## What to know first$([^]*?)(?=^## |$(?![^]))/m.exec(markdown)?.[1] ?? '').matchAll(/^- \*\*(.+?)\*\*/gm)].map(([, said]) => said!)

// The judges look at one machine. With several on the server, the page may not leave the others out.
function beside(run: Run, repo: string): string {
  const { on_server: all } = run
  if (!all) return ''
  const link = `<a href="${lineOf(repo, run, all.file, all.line)}">${all.value} machine${all.value === 1 ? '' : 's'}</a>`
  return all.value === 1 ? `<p>This server ran ${link}.</p>
` : `<p>This server ran ${link}. The programs that judge a round looked at one of them, and the chart shows that one. ${run.third ? `In this round the caller of the third machine waited <a href="${linesOf(repo, run.third)}">${escape(run.third.text)}</a>. ` : ''}${run.plain.answers === run.answers ? 'The same programs judged one machine of virtax alone.' : 'virtax alone had one machine, and another program measured it.'}</p>
`
}

// What the label says of the things around the servers is written down in the repository, and here these words lead there.
function labelled(run: Run, repo: string): string {
  const said = escape(label(run))
  if (run.storage) return said.replace(fourth, `<a href="${linesOf(repo, run.storage)}">${fourth}</a>`)
  if (run.caller) {
    const both = run.plain.same !== null
    const text = `<a href="${linesOf(repo, run.caller)}">${escape(run.caller.text)}</a>`
    const linked = near({ ...run.caller, text }, both)
    return said.replace(escape(near(run.caller, both)), () => linked)
  }
  return said
}

// What a reader of the row about the jobs has to know: what was lost, and which rounds it does not count.
function jobsHtml({ jobs, of, plain }: Tally, repo: string): string {
  if (!jobs) return ''
  const { lost, cause, unjudged } = jobs
  const quote = (one: Said): string => `"<a href="${linesOf(repo, one)}">${escape(one.text)}</a>"`
  const said = [
    ...(plain ? [] : ['No row of virtax alone stands beside this one.']),
    ...(lost.length > 0 ? [`${shown(lost.length)} of the ${shown(of.value)} rounds ${lost.length > 1 ? 'are' : 'is'} lost: ${lost.map((one) => `${quote(one)}.${one.alive ? ` The machine went on, but its old connection gave its last answer ${one.after} s after the crash.` : ''}`).join(' ')}`] : []),
    ...(cause ? [`<a href="${linesOf(repo, cause)}">${escape(cause.text)}</a>.`] : []),
    ...(unjudged.value > 0 ? [`<a href="${linesOf(repo, unjudged)}">${shown(unjudged.value)}</a> more ended without a verdict: ${unjudged.why.map((one) => `${quote(one)} (${shown(one.times)})`).join(', ')}.`] : []),
  ]
  return said.length > 0 ? `<p>On the computers of GitHub: ${said.join(' ')}</p>\n` : ''
}

// The build that is handed in comes first. No page plays a crash of it.
function handedHtml({ lab, twin, rounds, ways, third }: HandedIn): string {
  const share = ({ value, n, href }: HandedIn['rounds']): string => `<a href="${escape(href)}">${shown(value)} of ${shown(n)}</a>`
  const [first, second] = third.waits.map(({ value, href }) => `<a href="${escape(href)}">${value} s</a>`)
  return `<section id="handed-in">
<h2>The build that I hand in</h2>
<p>I crashed one real server twice in a row under load, ten times. ${share(rounds)} rounds were held: its machines went on, with their memory and their open connections. That was a trial, and no counted series.</p>
<p>Then the server died in five other ways, five times each. ${share(ways)} crashes were held. The others were hangs. The machine that is asked went on there too, by two of my three counting programs, and the third could not tell. The loaded one did by its one check.</p>
<p>Last I crashed another server, of a close kind (an AMD EPYC 4345P with 16 processors, where the first had a 4245P with 12), twice in a row under load, fifty times. ${share(third)} rounds were held, which is ${shown(2 * third.value)} crashes. Callers waited longer there: up to ${first} after the first crash of a round, and up to ${second} after the second. After the first one its second Linux waits 5 s for a USB controller that does not answer. That controller is away until the next crash, and after that one it worked again in ${share(third.back)} rounds, with no usual start between.</p>
<p>In the first days of January I crash that server every two hours in public. <a href="../live/">The live page</a> shows each time what became of its machines.</p>
<p>This is build ${lab}, public as ${twin}. The crashes that this page plays and counts below are of earlier builds, each named by its commit.</p>
</section>`
}

// The round that is shown can be of a build from before the 100-round build. Its reader has to know how the same crash went with that one, or
// that it was not counted.
function again(run: Run, { series, limits }: Evidence): string {
  const release = releaseIn(limits)
  if (!run.earlier || !release || buildIn(run).startsWith(release)) return ''
  const released = series.filter((one) => buildIn(one).startsWith(release))
  // The long series is this crash too, when it is of as many servers of the same kind.
  const later = released.find((one) => (isLong(one) ? one.real === run.real && one.servers === run.servers : !isRun(one) && one.like === run.id))
  const build = released[0] ? buildOf(released[0]) : `build ${release}`
  return `<p>This was my ${buildOf(run)}. ${later
    ? `My later ${build} did it again in <a href="#${rowOf(later)}">${shown(later.went_on.value)} of ${shown(later.of.value)}</a> crashes.`
    : `The table has no run of this crash with my later ${build}.`}</p>\n`
}

const computers = ({ cpu, plain }: Run): string => (!apart({ cpu, plain }) ? ''
  : `<p>The processor of the computer with virtax alone was an ${escape(plain.cpu)}, and the one of my run an ${escape(cpu)}.</p>\n`)

// A long series has its own part at the top. Here is only the round of it that the first page plays, and the moving picture is of another one.
function crash(run: Run, e: Evidence): string {
  const { repo } = e
  const long = isLong(run)
  return `<section id="${run.id}${long ? '-round' : ''}">
<h2>${long ? `The first of the ${shown(run.rounds.value)} crashes` : crashOf(run)}</h2>
<p>${labelled(run, repo)} <a href="../?run=${run.id}">Play it</a></p>
${again(run, e)}${run.real && !run.sample && !long ? movingHtml(run, e.moving) : ''}${beside(run, repo)}${computers(run)}${roundHtml(run, run, repo)}
${roundHtml(run.plain, run, repo)}
</section>`
}

// Under the count of the headline: the same crash on virtax alone. The build takes no such series in which a machine went on.
const besideHtml = (plain: Control, repo: string): string =>
  `<p class="beside">${plainOf(plain)}, on ${dayOf(plain)}: <a href="${linesOf(repo, plain.went_on)}">${shown(plain.went_on.value)} of ${shown(plain.of.value)}</a>. Each time the machine was lost, and started again from its disk.</p>\n`

export function evidenceHtml(e: Evidence): string {
  const sample = [...e.series, e.session].some((one) => one?.sample)
  // The long series of the 100-round build opens the page.
  const long = e.series.find(isLong)
  // Some servers stayed up.
  const part = e.series.find((one) => !isRun(one) && one.among !== undefined && one.among !== one.servers)
  // And what the caller of virtax alone met there, from the rounds that stand beside those of mine.
  const alone = e.series.filter(isRun).find((run) => run.real)?.plain.anew
  const wait = (one: Run['longest']): string => `<a href="${linesOf(e.repo, one)}">${escape(one.text)}</a>`
  // The wait of the caller whose machine no judge looked at.
  const second = e.series.flatMap(({ longest }) => (longest?.round ? [`${wait(longest)} in round ${escape(longest.round)}`] : []))
  const changed = e.changed.length === 0
    ? '<p>No file of virtax is changed yet.</p>'
    : `<p>These files differ from the ones that I took from virtax, or are new.</p>
<details>
<summary>All files</summary>
<ul class="files">
${e.changed.map((file) => `<li><code>${escape(file)}</code></li>`).join('\n')}
</ul>
</details>`
  return `<main class="evidence"${sample ? ' data-sample' : ''}>
${sample ? '<p class="sample-flag">Sample data. Not a run.</p>' : ''}
<header>
<p class="name"><a href="../">${mark}As You Were</a></p>
<nav aria-label="On this page">
<a href="../how/">How it works</a>
<a href="#counts">Counts</a>
<a href="#limits">Limits</a>
<a href="#changes">Changes</a>
<a href="../count/">Count a test on virtual servers</a>
<a href="../live/">Live</a>
<a href="${escape(e.repo)}">Code</a>
</nav>
</header>
<h1>${e.handed ? `The build I hand in held ${shown(e.handed.rounds.value)} of ${shown(e.handed.rounds.n)} and ${shown(e.handed.third.value)} of ${shown(e.handed.third.n)} rounds, and ${shown(e.handed.ways.value)} of ${shown(e.handed.ways.n)} crashes.` : long ? `${wentOn(long).join(' ')}.` : e.session ? 'An open Postgres transaction committed after the panic.' : 'The proof'}</h1>
${long && isRun(long) ? besideHtml(long.plain, e.repo) : ''}<p class="lead">Each number in a table is a link. It leads to the line of the raw file that holds it.</p>
${e.handed ? `\n${handedHtml(e.handed)}\n` : ''}${long ? `\n${loadsHtml(long, e.repo, releaseIn(e.limits) ?? 'none', e.handed)}\n` : ''}${e.session ? `\n${sessionHtml(e.session, e.repo)}\n` : ''}${e.watched ? `\n${kubernetesHtml(e.watched, e.kubernetes, e.repo)}\n` : ''}
<section>
<h2 id="counts">What I counted</h2>
<p>I crashed servers on purpose. Then I did the same to virtax as its makers publish it. There the machines must be lost, or my own rounds prove nothing. ${failed}</p>
${buildsIn(e.series).size > 1 ? `<p>My rounds are from more than one build. The table has the name of the build over its rows.${e.handed ? ' All of them are earlier than the one that I hand in.' : ''}</p>\n` : ''}${countsHtml(e.series, e.repo, releaseIn(e.limits) ?? 'none')}
${part ? `<p>Where ${crashOf(part).toLowerCase()}, only its own machines are counted.</p>\n` : ''}${second.length > 0 ? `<p>In the short series on the real server the longest wait was the one of a second caller, who asked the third machine: ${second.join(', and ')}. That machine is not counted.</p>\n` : ''}${alone ? `<p class="anew">There virtax alone lost the caller's connection, and a new one had an answer after ${alone.least.ms === alone.most.ms ? '' : `${wait(alone.least)} to `}${wait(alone.most)}.</p>\n` : ''}${e.series.map((one) => (isRun(one) ? '' : jobsHtml(one, e.repo))).join('')}<p>The lost writes are no fault of virtax. It is built that way: ${design} The writes of a round span a few seconds, so a 0 says how short the round was. <a href="${escape(e.file('../results/rented-controls-2/README.md'))}">Older writes survived</a> in a longer test.</p>
${e.series.some((one) => one.real) ? '' : '<p>All of this ran on virtual servers. A crash of a real one is not counted here yet.</p>\n'}<p>One machine went through a hundred crashes of two virtual servers. <a href="../count/">Count the lines in your own browser</a></p>
</section>

${e.series.filter(isRun).map((run) => crash(run, e)).join('\n\n')}

<section>
<h2 id="limits">Limits</h2>
<dl class="needs">
<div><dt>Kernel</dt><dd>${kernelLimit(e.kernels, ({ release, href }) => `<a href="${escape(href)}">${escape(release)}</a>`)}</dd></div>
<div><dt>Memory</dt><dd>It is set aside at the start, which takes one restart.</dd></div>
<div><dt>Secure Boot and AVIC</dt><dd>Both have to be off. virtax's installer switches AVIC on, and mine switches it off.</dd></div>
</dl>
<ul>
${firstLimits(e.limits).map((said) => `<li>${words(said, e.file)}</li>`).join('\n')}
</ul>
<p>What this does not do, and what it costs. The list is the one of the repository.</p>
<details>
<summary>All limits</summary>
${plainHtml(e.limits, e.file)}
</details>
</section>

<section>
<h2>Earlier work</h2>
<p>A second kernel that takes over from a crashed one is not my idea: Otherworld (2010), ReHype (2011), Kmorph (2025).</p>
</section>

<section>
<h2 id="changes">What I changed in virtax</h2>
${changed}
</section>
${e.tryCommand ? `\n<section>\n<h2>Run it yourself</h2>\n<p>On a Linux computer with KVM. The <a href="${e.repo}#try-it">README</a> says what it needs, and what it runs today.</p>\n<pre><code>${escape(e.tryCommand)}</code></pre>\n</section>` : ''}
</main>`
}
