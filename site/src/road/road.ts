// The run step by step: what happened, said once, and under it one item for each server, with its time and a link to its line
// of the raw file.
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
export const folder = (run: Pick<Run, 'id' | 'sample'>): string => `${run.sample ? 'site/tests/rounds' : 'results'}/${run.id}`

// The events of one step, one for each server at most. When a server takes the same step again, that is a new one.
export function steps(run: Run): RunEvent[][] {
  const all: RunEvent[][] = []
  for (const e of run.events) {
    const open = all.findLast((step) => step[0]!.step === e.step)
    if (open && !open.some((other) => other.server === e.server)) open.push(e)
    else all.push([e])
  }
  return all
}

const kind = (e: RunEvent): string => (e.kind === 'recorded' ? '' : ` <span class="kind">${escape(e.kind)}</span>`)

function item(run: Run, repo: string, e: RunEvent, alike: boolean): string {
  const who = e.server === 0 ? 'Caller' : `Server ${e.server}`
  const count = e.count === null ? '' : ` <span class="at-count">count ${shown(e.count)}</span>`
  return `<li id="${id(e)}" data-step="${e.step}" data-server="${e.server}" data-t="${e.t_ms}">
<span class="t">${shown(e.t_ms)} ms</span>
<span class="who">${who}${count}${alike ? '' : kind(e)}</span>
<code>${escape(e.text)}</code>
<a href="${repo}/blob/${run.commit}/${folder(run)}/${escape(e.file)}#L${e.line}">${escape(e.file)}:${e.line}</a>
</li>`
}

function step(run: Run, repo: string, events: RunEvent[]): string {
  const first = events[0]!
  // What is the same for all of them is said once.
  const alike = events.every((e) => e.kind === first.kind)
  return `<li class="step" data-step="${first.step}">
<h3>${word[first.step]}${alike ? kind(first) : ''}</h3>
<ol class="events" style="--lanes:${events.length}">
${events.map((e) => item(run, repo, e, alike)).join('\n')}
</ol>
</li>`
}

export function roadHtml(run: Run, repo: string, has: { proof: boolean }): string {
  const all = steps(run)
  return `<section class="road" id="run" data-repo="${escape(repo)}">
<h2>The run, event by event</h2>
<nav class="rail" aria-label="Steps of the run"><ol>
${all.map(([e]) => `<li><a href="#${id(e!)}"><span class="step-name">${name[e!.step]}</span> <span class="t" data-t="${e!.t_ms}">${shown(e!.t_ms)} ms</span></a></li>`).join('\n')}
</ol></nav>
<ol class="steps">
${all.map((events) => step(run, repo, events)).join('\n')}
</ol>
<div class="close"><p>Pause: ${shown(run.pause_ms)} ms.</p>${has.proof ? '<a href="evidence/">See the proof</a>' : ''}</div>
</section>`
}
