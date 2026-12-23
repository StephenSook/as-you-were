// The count around the crash, as the caller saw it: a step line with a hole where no answer came.
// Drawn as SVG text at build time, so the chart is in the page without scripts.
import { type Control, type Run, silenceOver } from '../data/run.ts'
import { folder } from '../road/road.ts'
import { shown } from '../stage/render.ts'

// The window of the chart, fixed before any data: from 2 s before the first panic to 5 s after it. When the recording begins
// later than that, the chart begins with it.
const BEFORE_MS = 2000
const AFTER_MS = 5000

const W = 880
const H = 380
export const plot = { left: 76, right: W - 28, top: 36, bottom: H - 48 }

const panicOf = (run: Run | Control): number => run.events.find((e) => e.step === 'panic')!.t_ms
const beforeOf = (run: Run | Control): number => Math.min(BEFORE_MS, panicOf(run) - run.samples[0]![0])

export function windowOf(run: Run | Control, before = beforeOf(run)): { from: number; to: number; rows: { t: number; count: number; line: number }[]; low: number; high: number } {
  const panic = panicOf(run)
  const from = panic - before
  const to = panic + AFTER_MS
  const rows = run.samples
    .map(([t, count], i) => ({ t, count, line: run.sample_lines[i]! }))
    .filter((row) => row.t >= from && row.t <= to)
  const counts = rows.map((row) => row.count)
  return { from, to, rows, low: Math.min(...counts), high: Math.max(...counts) }
}

// The same chart for a run and for a control. A control says in its caption what it is, and its line ends at the crash.
// `beside` is the run that stands next to a control: both charts then have the same scale.
export function chartHtml(run: Run | Control, repo: string, beside?: Run): string {
  const control = 'role' in run ? run : null
  const name = control ? 'control' : 'run'
  const own = windowOf(run, beside && beforeOf(beside))
  const { from, to, rows, low } = own
  const other = beside && windowOf(beside)
  const high = low + Math.max(own.high - low, other ? other.high - other.low : 0)
  const x = (t: number) => plot.left + ((t - from) / (to - from)) * (plot.right - plot.left)
  const y = (count: number) => plot.bottom - ((count - low) / (high - low)) * (plot.bottom - plot.top)
  const at = (n: number) => n.toFixed(1)

  // One piece of line for each stretch of answers. Each count holds until the next answer.
  const silence = silenceOver(run.samples)
  let d = ''
  const holes: [number, number][] = []
  rows.forEach((row, i) => {
    const before = rows[i - 1]
    if (!before || row.t - before.t > silence) {
      if (before) holes.push([i - 1, i])
      d += `M${at(x(row.t))} ${at(y(row.count))}`
    } else d += `H${at(x(row.t))}V${at(y(row.count))}`
  })

  const first = rows[0]!
  const last = rows.at(-1)!
  const edge = rows[holes[0]?.[0] ?? 0]!
  const ticks = rows.filter((row) => row.t % 1000 === 0)
  const panics = run.events.filter((e) => e.step === 'panic')
  const hole = holes.map(([a, b]) => {
    const [left, right] = [rows[a]!, rows[b]!]
    return `<rect class="silence" x="${at(x(left.t))}" y="${plot.top}" width="${at(x(right.t) - x(left.t))}" height="${plot.bottom - plot.top}"/>
<text class="note" x="${at((x(left.t) + x(right.t)) / 2)}" y="${plot.top - 12}" text-anchor="middle">no answer for ${shown(right.t - left.t)} ms</text>
<circle class="end" cx="${at(x(left.t))}" cy="${at(y(left.count))}" r="5"/>
<circle class="end" cx="${at(x(right.t))}" cy="${at(y(right.count))}" r="5"/>
<text class="value" x="${at(x(left.t) - 12)}" y="${at(y(left.count) - 12)}" text-anchor="end">${shown(left.count)}</text>
<text class="value" x="${at(x(right.t) + 12)}" y="${at(y(right.count) + 24)}">${shown(right.count)}</text>`
  })
  if (control) {
    // The silence reaches past the end of the chart. How long it was is written on it.
    const { from: since, ms, back } = control.silence
    const until = Math.min(to, control.silence.to)
    holes.length = 0
    const count = rows.find((row) => row.t === since)!.count
    hole.splice(0, hole.length, `<rect class="silence" x="${at(x(since))}" y="${plot.top}" width="${at(x(until) - x(since))}" height="${plot.bottom - plot.top}"/>
<text class="note" x="${at((x(since) + x(until)) / 2)}" y="${plot.top - 12}" text-anchor="middle">${back === null ? `no answer any more, for ${shown(ms)} ms` : `no answer for ${shown(ms)} ms, then the count began again at ${shown(back)}`}</text>
<circle class="end" cx="${at(x(since))}" cy="${at(y(count))}" r="5"/>
<text class="value" x="${at(x(since) - 12)}" y="${at(y(count) - 12)}" text-anchor="end">${shown(count)}</text>`)
  }
  const said = control
    ? [`Then no answer came for ${shown(control.silence.ms)} ms. ${control.silence.back === null ? 'The recording ends there.' : `The count began again at ${shown(control.silence.back)}.`}`]
    : holes.map(([a, b]) => `Then no answer came for ${shown(rows[b]!.t - rows[a]!.t)} ms. The count went on with ${shown(rows[b]!.count)} at ${shown(rows[b]!.t)} ms.`)
  const csv = `${repo}/blob/${run.commit}/${folder(run)}/count.csv`

  return `<figure class="round">
<div class="wide">
<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-labelledby="${name}-title ${name}-desc" data-${name}="${run.id}" data-silence="${silence}" data-t0="${from}" data-t1="${to}" data-y0="${low}" data-y1="${high}">
<title id="${name}-title">${control ? 'Control: the' : 'The'} count that the caller saw, around the crash</title>
<desc id="${name}-desc">The count rose from ${shown(first.count)} at ${shown(first.t)} ms to ${shown(edge.count)} at ${shown(edge.t)} ms. ${said.join(' ')}${control ? '' : ` It reached ${shown(last.count)} at ${shown(last.t)} ms.`}</desc>
<line class="grid" x1="${plot.left}" x2="${plot.right}" y1="${at(y(low))}" y2="${at(y(low))}"/>
<line class="grid" x1="${plot.left}" x2="${plot.right}" y1="${at(y(high))}" y2="${at(y(high))}"/>
<text class="tick" x="${plot.left - 12}" y="${at(y(low) + 5)}" text-anchor="end">${shown(low)}</text>
${high === own.high ? `<text class="tick" x="${plot.left - 12}" y="${at(y(high) + 5)}" text-anchor="end">${shown(high)}</text>` : ''}
${ticks.map((row) => `<text class="tick" x="${at(x(row.t))}" y="${plot.bottom + 26}" text-anchor="${row === last ? 'end' : 'middle'}">${shown(row.t)} ms</text>`).join('\n')}
${hole.join('\n')}
${panics.map((e) => `<line class="panic" x1="${at(x(e.t_ms))}" x2="${at(x(e.t_ms))}" y1="${plot.top}" y2="${plot.bottom}"><title>Server ${e.server}: panic at ${shown(e.t_ms)} ms</title></line>`).join('\n')}
<text class="note" x="${at(x(panics[0]!.t_ms) - 8)}" y="${plot.bottom - 10}" text-anchor="end">panic</text>
<path class="count" d="${d}"/>
<g class="probe" hidden><line y1="${plot.top}" y2="${plot.bottom}"/><circle r="5"/></g>
</svg>
</div>
<p class="readout" aria-hidden="true"></p>
<figcaption>${control ? `Control: the same crash on virtax as its makers publish it. It must fail, and it failed. Recording <code>${run.id}</code>.` : `The count over time, on the caller's clock. The dashed lines are the panics. Run <code>${run.id}</code>.`}</figcaption>
<details>
<summary>The rows of the chart</summary>
<table class="rows">
<caption>One row for each answer that the caller got. No row where no answer came.</caption>
<thead><tr><th scope="col">Time in ms</th><th scope="col">Count</th></tr></thead>
<tbody>
${rows.map((row) => `<tr><td class="num"><a href="${csv}#L${row.line}">${shown(row.t)}</a></td><td class="num"><a href="${csv}#L${row.line}">${shown(row.count)}</a></td></tr>`).join('\n')}
</tbody>
</table>
</details>
</figure>`
}
