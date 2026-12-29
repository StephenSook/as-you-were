// The count around the crash, as the caller saw it: a step line with a hole where no answer came.
// Drawn as SVG text at build time, so the chart is in the page without scripts.
import type { Control, Run } from '../data/run.ts'
import { type Window, windowOf } from '../data/window.ts'
import { shown } from '../stage/render.ts'

const W = 880
const H = 380
export const plot = { left: 76, right: W - 28, top: 36, bottom: H - 48 }

// The same chart for a run and for the round of virtax alone beside it. Both have the same scale, and the line of the second
// one ends with its last answer, which can come a moment after the panic.
export function chartSvg(round: Run | Control, beside: Run): string {
  const control = 'role' in round
  const name = control ? 'control' : 'run'
  const own = windowOf(round, beside)
  const { from, to, rows, low } = own
  const height = ({ high, low }: Window): number => high - low
  const high = low + Math.max(height(own), height(windowOf(beside)))
  const x = (t: number) => plot.left + ((t - from) / (to - from)) * (plot.right - plot.left)
  const y = (count: number) => plot.bottom - ((count - low) / (high - low)) * (plot.bottom - plot.top)
  const at = (n: number) => n.toFixed(1)

  const first = rows[0]!
  const last = rows.at(-1)!
  // On virtax alone the silence reaches to the end of the chart, and past it.
  const silences: [number, number][] = control ? [[last.t, to]] : round.silences
  // One piece of line for each stretch of answers. Each count holds until the next answer.
  let d = ''
  const holes: [typeof first, typeof first][] = []
  rows.forEach((row, i) => {
    const before = rows[i - 1]
    const silent = before && silences.some(([since, until]) => before.t === since && row.t === until)
    if (silent) holes.push([before, row])
    d += !before || silent ? `M${at(x(row.t))} ${at(y(row.count))}` : `H${at(x(row.t))}V${at(y(row.count))}`
  })

  const panics = round.events.filter((e) => e.step === 'panic')
  const [word, called] = panics[0]!.ordered ? ['order', 'order to crash'] : ['panic', 'panic']
  // The times under the chart are times of the recording: the crash, the comeback, and the ends where they have room.
  const marks = [panics[0]!.t_ms, ...(holes[0] ? [holes[0][1].t] : [])]
  const ends = (control ? [first] : [first, last]).map((row) => row.t).filter((t) => marks.every((mark) => Math.abs(x(mark) - x(t)) >= 100))
  const ticks = [...marks, ...ends].sort((a, b) => a - b)

  const shade = (since: number, until: number, words: string): string =>
    `<rect class="silence" x="${at(x(since))}" y="${plot.top}" width="${at(x(until) - x(since))}" height="${plot.bottom - plot.top}"/>
<text class="note" x="${at((x(since) + x(until)) / 2)}" y="${plot.top - 12}" text-anchor="middle">${words}</text>`
  const end = (row: typeof first): string => `<circle class="end" cx="${at(x(row.t))}" cy="${at(y(row.count))}" r="5"/>`
  // The count stands before the line of the panic where that line would run through it.
  const clear = (row: typeof first): number =>
    Math.min(x(row.t) - 12, ...(y(row.count) - 12 > plot.top ? panics.map((e) => x(e.t_ms)).filter((line) => line < x(row.t) && line > x(row.t) - 50).map((line) => line - 7) : []))
  const before = (row: typeof first): string => `${end(row)}<text class="value" x="${at(clear(row))}" y="${at(y(row.count) - 12)}" text-anchor="end">${shown(row.count)}</text>`
  const drawn = control
    ? [`${shade(last.t, to, 'no answer any more')}${before(last)}`]
    // Only the silence of the crash has its words. One that begins where it ends has its length alone, and any other is seen, and is
    // in the rows. What was answered lies over all of them.
    : [
      ...holes.map(([left, right], i) => shade(left.t, right.t, i === 0 ? `no answer for ${shown(right.t - left.t)} ms` : left === holes[0]![1] ? `${shown(right.t - left.t)} ms` : '')),
      ...holes.map(([left, right], i) => i > 0 ? end(right) : `${before(left)}${end(right)}<text class="value next" x="${at(x(right.t) + 12)}" y="${at(y(right.count) + 24)}">${shown(right.count)}</text>`),
    ]
  const said = control
    ? ['Then no answer came any more.']
    : holes.map(([a, b]) => `Then no answer came for ${shown(b.t - a.t)} ms. The count went on with ${shown(b.count)} at ${shown(b.t)} ms.`)
  const edge = holes[0]?.[0] ?? last
  const id = `${beside.id}-${name}`

  // The word at the crash keeps clear of the line, which can be high or low at the crash.
  const risen = y(edge.count) < (plot.top + plot.bottom) / 2
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-labelledby="${id}-title ${id}-desc" data-${name}="${beside.id}" data-silences="${silences.map((one) => one.join('-')).join(' ')}" data-t0="${from}" data-t1="${to}" data-y0="${low}" data-y1="${high}">
<title id="${id}-title">${control ? 'Virtax alone: the' : 'The'} count that the caller saw, around the crash</title>
<desc id="${id}-desc">The count rose from ${shown(first.count)} at ${shown(first.t)} ms to ${shown(edge.count)} at ${shown(edge.t)} ms. ${said.join(' ')}${control ? '' : ` It reached ${shown(last.count)} at ${shown(last.t)} ms.`}</desc>
<line class="grid" x1="${plot.left}" x2="${plot.right}" y1="${at(y(low))}" y2="${at(y(low))}"/>
<line class="grid" x1="${plot.left}" x2="${plot.right}" y1="${at(y(high))}" y2="${at(y(high))}"/>
<text class="tick" x="${plot.left - 12}" y="${at(y(low) + 5)}" text-anchor="end">${shown(low)}</text>
${high === own.high ? `<text class="tick" x="${plot.left - 12}" y="${at(y(high) + 5)}" text-anchor="end">${shown(high)}</text>` : ''}
${ticks.map((t) => `<text class="tick${marks.includes(t) ? '' : ' edge'}" x="${at(x(t))}" y="${plot.bottom + 26}" text-anchor="${t === last.t ? 'end' : 'middle'}">${shown(t)} ms</text>`).join('\n')}
${drawn.join('\n')}
${panics.map((e) => `<line class="panic" x1="${at(x(e.t_ms))}" x2="${at(x(e.t_ms))}" y1="${plot.top}" y2="${plot.bottom}"><title>Server ${e.server}: ${called} at ${shown(e.t_ms)} ms</title></line>`).join('\n')}
<text class="note word"${risen ? ' data-low' : ''} x="${at(x(panics[0]!.t_ms) - 8)}" y="${risen ? plot.bottom - 12 : plot.top + 16}" text-anchor="end">${word}</text>
<path class="count" d="${d}"/>
<g class="probe" hidden><line y1="${plot.top}" y2="${plot.bottom}"/><circle r="5"/></g>
</svg>`
}
