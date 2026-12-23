// The table of runs and controls. Each number in it is a link to the line that the facts file names.
import type { Fact, Facts } from '../data/run.ts'
import { shown } from '../stage/render.ts'

// The rows of the table and the fact that each one reads. A row without its fact is not shown.
const rows: [string, string][] = [
  ['run-a', 'One server crashes. Its machine goes on.'],
  ['run-b', 'Every server crashes at the same moment. The machines go on.'],
  ['control-plain', 'Control: virtax as its makers publish it'],
  ['control-no-kept-disk', 'Control: mine without the kept disk'],
  ['control-no-capture', 'Control: mine without the capture of the processors'],
]

function says(fact: Fact): string {
  if (fact.must_fail) return fact.value === 0 ? 'This one fails, as it must.' : 'It must fail, and it did not.'
  return fact.value === fact.n ? 'It went on in every round.' : 'It did not go on in every round.'
}

export function factRow(id: string, fact: Fact, repo: string): string {
  const [path, line] = fact.source_line.split(':')
  const link = (text: string) => `<a href="${repo}/blob/${fact.commit}/${path}#L${line}">${text}</a>`
  const label = rows.find(([row]) => row === id)?.[1] ?? id
  return `<tr data-fact="${id}"${fact.must_fail ? ' class="control"' : ''}>
<th scope="row">${label}</th>
<td class="num">${link(shown(fact.n))}</td>
<td class="num">${link(shown(fact.value))}</td>
${fact.worst === null ? '<td class="none">no pause to measure</td>' : `<td class="num">${link(`${shown(fact.worst)} ms`)}</td>`}
<td>${says(fact)}</td>
</tr>`
}

export function factsHtml(facts: Facts, repo: string): string {
  const shownRows = rows.filter(([id]) => facts[id]).map(([id]) => factRow(id, facts[id]!, repo))
  return `<div class="wide"><table class="facts">
<thead><tr><th scope="col">What ran</th><th scope="col">Rounds</th><th scope="col">Went on</th><th scope="col">Longest pause</th><th scope="col">Result</th></tr></thead>
<tbody>
${shownRows.join('\n')}
</tbody>
</table></div>`
}
