// A long series of one crash under several loads: how often the machine went on, how long each caller waited, and what that can show.
import { escape, linesOf } from '../data/link.ts'
import type { HandedIn } from '../data/handed.ts'
import { buildIn } from '../data/release.ts'
import type { Counted, Loads, Long, Said } from '../data/run.ts'
import { buildOf, crashOf, loadsOf, shown } from '../stage/render.ts'

// The drawing begins at 0 and ends here, whatever the waits are. The build refuses a longer one.
export const SCALE_MS = 4000

const W = 880
const H = 360
const plot = { left: 84, right: W - 4, top: 24, bottom: H - 56 }

// One bar for each crash, in a group for each load.
export function waitsSvg(id: string, { each, shortest, longest }: Loads): string {
  const at = (n: number) => n.toFixed(1)
  const y = (ms: number) => plot.bottom - (ms / SCALE_MS) * (plot.bottom - plot.top)
  const space = 28
  const step = (plot.right - plot.left - space * each.length) / each.reduce((sum, { waits }) => sum + waits.length, 0)
  let x = plot.left + space / 2
  const groups = each.map(({ name, waits }) => {
    const from = x
    const bars = waits.map(([round, ms]) => {
      const bar = `<rect x="${at(x)}" y="${at(y(ms))}" width="${at(step * 0.7)}" height="${at(plot.bottom - y(ms))}"><title>${round}, ${name}: ${shown(ms)} ms</title></rect>`
      x += step
      return bar
    })
    const middle = (from + x - step * 0.3) / 2
    x += space
    return `<g data-load="${name}">${bars.join('')}<text class="load" x="${at(middle)}" y="${plot.bottom + 14}" dominant-baseline="hanging" text-anchor="middle">${name}</text></g>`
  })
  const grid = [0, SCALE_MS / 2, SCALE_MS].map((ms) => `<line class="grid" x1="${plot.left}" x2="${plot.right}" y1="${at(y(ms))}" y2="${at(y(ms))}"/>
<text class="tick" x="${plot.left - 10}" y="${at(y(ms))}" dominant-baseline="central" text-anchor="end">${ms === 0 ? 0 : `${ms / 1000} s`}</text>`)
  return `<svg class="waits" viewBox="0 0 ${W} ${H}" role="img" aria-labelledby="${id}-title ${id}-desc" data-y0="0" data-y1="${SCALE_MS}">
<title id="${id}-title">How long the caller heard nothing in each crash</title>
<desc id="${id}-desc">From ${shown(shortest.value)} to ${shown(longest.value)} ms. ${each.map(({ name, waits }) => `${name}: ${waits.length} crashes, at most ${shown(Math.max(...waits.map(([, ms]) => ms)))} ms`).join('. ')}.</desc>
${grid.join('\n')}
${groups.join('\n')}
</svg>`
}

export function loadsHtml(one: Long, repo: string, release: string, handed: HandedIn | null = null): string {
  const { id, loads, folder, kept, rounds, went_on, of } = one
  const link = (to: Counted, text = shown(to.value)): string => `<a href="${linesOf(repo, to)}">${text}</a>`
  const quote = (to: Said): string => `<a href="${linesOf(repo, to)}">${escape(to.text)}</a>`
  const share = (some: Counted, all: Counted): string => link(some, `${shown(some.value)} of ${shown(all.value)}`)
  const server = crashOf(one).replace(/ crash.*$/, '').toLowerCase()
  return `<section id="${id}" data-tally="${id}">
<h2>${shown(rounds.value)} crashes of ${server}</h2>
<p>I crashed its Linux under ${loadsOf(loads)}${handed ? ', and restarted the server before each crash' : ''}. The machine went on after ${share(went_on, of)} crashes. ${handed ? `My <a href="${escape(handed.hundred.href)}">third count</a> of the same rounds says so of ${handed.hundred.went} and leaves ${handed.hundred.open} undecided. This was an earlier build, ${buildIn(one)}.` : `This was ${buildOf(one)}.`}</p>
<figure class="waited">
${waitsSvg(id, loads)}
<figcaption class="small">One bar for each crash: how long its caller heard nothing, from ${link(loads.shortest)} to ${link(loads.longest)} ms. In ${link(loads.over)} of them it was more than 3 s. "${quote(loads.same)}." The caller's own TCP asked again later.</figcaption>
</figure>
<table class="loads">
<thead><tr><th scope="col">Load</th><th scope="col">The machine went on</th></tr></thead>
<tbody>
${loads.each.map((load) => `<tr><th scope="row"><b>${load.name}</b>: ${quote(load.words)}</th><td class="num">${share(load.went_on, load.of)}</td></tr>`).join('\n')}
</tbody>
</table>
<p>If the rounds are independent and each has the same chance, the true share for crashes like these is at least ${link(loads.least)}%, ${quote(loads.sure)}. My rounds cannot show that they are: it was one server, under ${loadsOf(loads)}. ${quote(loads.plan)}. <a href="${repo}/tree/${kept}/${folder.split('/').slice(0, -1).join('/')}">All rounds</a></p>
</section>`
}
