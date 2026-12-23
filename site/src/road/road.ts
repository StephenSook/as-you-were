// The run as a list: one item for each event, with its time and a link to its line of the raw file.
// Like the stage it is HTML text, written by the build and again by the browser for another run.
import type { Run, RunEvent, Step } from '../data/run.ts'
import { shown, word } from '../stage/render.ts'

const escape = (text: string): string =>
  text.replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]!)

// The short name of a step, for the rail.
const name: Record<Step, string> = {
  panic: 'Crash',
  second_linux: 'Second Linux',
  machine_runs: 'Machines run',
  full_server: 'Full server',
  protected: 'Protected',
  kernel_changed: 'New kernel',
}

const id = (e: RunEvent): string => `at-${e.t_ms}-${e.server}-${e.step}`

// Where a run's raw files lie in the repository.
export const folder = (run: Run): string => `${run.sample ? 'site/tests/rounds' : 'results'}/${run.id}`

function item(run: Run, repo: string, e: RunEvent): string {
  const who = e.server === 0 ? 'Caller' : `Server ${e.server}`
  const kind = e.kind === 'recorded' ? '' : ` <span class="kind">${escape(e.kind)}</span>`
  const count = e.count === null ? '' : ` <span class="at-count">count ${shown(e.count)}</span>`
  return `<li id="${id(e)}" data-step="${e.step}" data-server="${e.server}" data-t="${e.t_ms}">
<span class="t">${shown(e.t_ms)} ms</span>
<span class="who">${who}</span>
<span class="what">${word[e.step]}${count}${kind}</span>
<code>${escape(e.text)}</code>
<a href="${repo}/blob/${run.commit}/${folder(run)}/${escape(e.file)}#L${e.line}">${escape(e.file)}, line ${e.line}</a>
</li>`
}

export function roadHtml(run: Run, repo: string): string {
  // The first event of each step: the stops of the rail and the marks of the ruler.
  const firsts = run.events.filter((e, i) => run.events.findIndex((other) => other.step === e.step) === i)
  return `<section class="road" id="run" data-repo="${escape(repo)}">
<h2>The run, event by event</h2>
<nav class="rail" aria-label="Steps of the run"><ol>
${firsts.map((e) => `<li><a href="#${id(e)}">${name[e.step]} <span class="t">${shown(e.t_ms)} ms</span></a></li>`).join('\n')}
</ol></nav>
<ol class="ruler" aria-hidden="true">
${firsts.map((e) => `<li data-t="${e.t_ms}">${shown(e.t_ms)}</li>`).join('\n')}
</ol>
<ol class="events">
${run.events.map((e) => item(run, repo, e)).join('\n')}
</ol>
</section>`
}
