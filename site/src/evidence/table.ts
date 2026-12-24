// What was counted over all rounds. Each number in it is a link to the line that holds it.
import { lineOf, linesOf } from '../data/link.ts'
import type { Control, Counted, Run } from '../data/run.ts'
import { crashOf, shown } from '../stage/render.ts'

const link = (href: string, text: string): string => `<a href="${href}">${text}</a>`

export function countsHtml(runs: Run[], repo: string): string {
  const number = (one: Counted, more = ''): string => link(linesOf(repo, one), shown(one.value) + more)
  // Two numbers that stand on one line are one link.
  const share = (some: Counted, all: Counted): string =>
    linesOf(repo, some) === linesOf(repo, all) ? link(linesOf(repo, some), `${shown(some.value)} of ${shown(all.value)}`) : `${number(some)} of ${number(all)}`

  // A phone shows a row as a list, with the name of the column in each line of it. The roles keep it a table for a screen reader.
  const heads = ['Rounds', 'Machines that went on', 'Longest wait of a caller', 'Confirmed writes that survived']
  const row = (what: string, round: Run | Control, wait: string): string => {
    const cells = [number(round.rounds), share(round.went_on, round.of), wait, round.writes ? share(round.writes.kept, round.writes.of) : 'not counted']
    return `<tr role="row" data-round="${round.folder}"${'role' in round ? ' class="control"' : ''}>
<th role="rowheader" scope="row">${what}</th>
${cells.map((cell, i) => `<td role="cell" class="${/>\d/.test(cell) ? 'num' : 'none'}" data-head="${heads[i]}">${cell}</td>`).join('\n')}
</tr>`
  }

  const rows = runs.flatMap((run) => {
    const { plain } = run
    return [
      row(`${crashOf(run)}, with my change`, run, number(run.longest, ` ${run.longest.unit}`)),
      row(`The same on plain virtax ${plain.version.replace('vx ', 'v')}`, plain, link(lineOf(repo, plain, plain.again.file, plain.again.line), 'started again')),
    ]
  })
  return `<table class="counts" role="table">
<thead role="rowgroup"><tr role="row">${['What crashed', ...heads].map((head) => `<th role="columnheader" scope="col">${head}</th>`).join('')}</tr></thead>
<tbody role="rowgroup">
${rows.join('\n')}
</tbody>
</table>`
}
