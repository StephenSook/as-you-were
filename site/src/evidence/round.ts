// One round: the count of the caller as a chart, what the server's own console said beside it, and the rows of the chart.
import { escape, lineOf } from '../data/link.ts'
import type { Control, Run } from '../data/run.ts'
import { windowOf } from '../data/window.ts'
import { buildOf, plainOf, shown } from '../stage/render.ts'
import { chartSvg } from './chart.ts'

export function roundHtml(round: Run | Control, beside: Run, repo: string): string {
  const { console: log } = round
  const at = (file: string, line: number, text: string): string => `<a href="${lineOf(repo, round, file, line)}"><code>${escape(text)}</code></a>`
  const row = ({ t, count, line }: { t: number; count: number; line: number }): string => {
    const cell = (n: number): string => `<td class="num"><a href="${lineOf(repo, round, round.answers, line)}">${shown(n)}</a></td>`
    return `<tr>${cell(t)}${cell(count)}</tr>`
  }
  const quote = ({ file, line, text }: { file: string; line: number; text: string }): string => at(file, line, text)
  // The other rounds have the time at which the line of the panic was seen.
  const order = round.events[0]!.ordered ? '\n<p>The files of this round have the time of the order to crash, and not that of the panic. The chart shows the order.</p>' : ''
  const end = 'role' in round
    ? round.lost.broke
      ? `<p>The connection broke at ${shown(round.lost.t_ms)} ms: ${quote(round.lost)}. The machine started again: ${quote(round.again)}.</p>`
      : `<p>No answer came on the connection any more. At ${shown(round.lost.t_ms)} ms the caller stopped waiting, because a new start of the machine had answered on another one: ${quote(round.lost)}. The programs that judge the round say: ${quote(round.again)}.</p>`
    : '<p>Only a Linux that a crash started has <code>elfcorehdr</code> among its arguments.</p>'

  return `<figure class="round">
<figcaption>${'role' in round ? plainOf(round) : `With my change <span class="build">${buildOf(round)}</span>`}</figcaption>
<div class="drawn">
${chartSvg(round, beside)}
</div>
<div class="console">
<h3>The console of ${round.servers === 1 ? 'the server' : `server ${log.server}`}</h3>
<ol>
${log.lines.map(({ line, text }) => `<li>${at(log.file, line, text)}</li>`).join('\n')}
</ol>
${end}${order}
</div>
<p class="readout" aria-hidden="true"></p>
<details>
<summary>The rows of the chart</summary>
<table class="rows">
<caption>One row for each answer that the caller got.${round.times === 'ns' ? ' The file has its times in ns. Here they are in ms from the first question on.' : ''}</caption>
<thead><tr><th scope="col">Time in ms</th><th scope="col">Count</th></tr></thead>
<tbody>
${windowOf(round, beside).rows.map(row).join('\n')}
</tbody>
</table>
</details>
</figure>`
}
