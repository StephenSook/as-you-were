// What was counted over all rounds. Each number in it is a link to the line that holds it.
import { lineOf, linesOf } from '../data/link.ts'
import type { Counted, Tally } from '../data/run.ts'
import { buildOf, crashOf, loadsOf, plainOf, shown } from '../stage/render.ts'

const link = (href: string, text: string): string => `<a href="${href}">${text}</a>`

// The series of each build of mine, in the order in which the builds come up.
export function buildsIn(series: Tally[]): Map<string, Tally[]> {
  const builds = new Map<string, Tally[]>()
  for (const one of series) builds.set(buildOf(one), [...(builds.get(buildOf(one)) ?? []), one])
  return builds
}

// Where the row of a series can be found.
export const rowOf = ({ id }: Pick<Tally, 'id'>): string => `row-${id}`

export function countsHtml(series: Tally[], repo: string, release: string): string {
  const number = (one: Counted): string => link(linesOf(repo, one), shown(one.value))
  // Two numbers that stand on one line are one link.
  const share = (some: Counted, all: Counted): string =>
    linesOf(repo, some) === linesOf(repo, all) ? link(linesOf(repo, some), `${shown(some.value)} of ${shown(all.value)}`) : `${number(some)} of ${number(all)}`

  // A phone shows a row as a list, with the name of the column in each line of it. The roles keep it a table for a screen reader.
  const heads = ['Rounds', 'Machines that went on', 'Longest wait of a caller', 'Confirmed writes that survived']
  const row = (id: string, what: string, round: Tally | NonNullable<Tally['plain']>, wait: string): string => {
    const cells = [number(round.rounds), share(round.went_on, round.of), wait, round.writes ? share(round.writes.kept, round.writes.of) : 'not counted']
    return `<tr role="row"${'role' in round ? ' class="control"' : ` id="${rowOf({ id })}"`} data-tally="${id}" data-round="${round.folder}">
<th role="rowheader" scope="row">${what}</th>
${cells.map((cell, i) => `<td role="cell" class="${/>\d/.test(cell) ? 'num' : 'none'}" data-head="${heads[i]}">${cell}</td>`).join('\n')}
</tr>`
  }

  const rows = (one: Tally): string[] => {
    const { id, plain, longest, jobs, loads } = one
    return [
      row(id, `${crashOf(one)}${jobs ? ' on a public computer of GitHub' : ''}${loads ? ` under ${loadsOf(loads)}` : ''}, with my change`, one, longest ? link(linesOf(repo, longest), longest.text) : 'not measured'),
      // On virtax alone a long series was not played under its loads. The crash beside it has a row of its own.
      ...(plain && !loads ? [row(id, `The same on ${plainOf(plain)}`, plain, link(lineOf(repo, plain, plain.again.file, plain.again.line), 'started again'))] : []),
    ]
  }
  // The rounds are not all of one build, and nobody may take one for another. So the name of the build stands over its rows.
  const groups = [...buildsIn(series)].map(([build, own]) => `<tbody role="rowgroup">
<tr role="row"><th class="build" role="rowheader" scope="rowgroup" colspan="${heads.length + 1}">My ${build}${build.startsWith(`build ${release}`) ? ', of the 100 rounds' : ''}</th></tr>
${own.flatMap(rows).join('\n')}
</tbody>`)
  return `<table class="counts" role="table">
<thead role="rowgroup"><tr role="row">${['What crashed', ...heads].map((head) => `<th role="columnheader" scope="col">${head}</th>`).join('')}</tr></thead>
${groups.join('\n')}
</table>`
}
