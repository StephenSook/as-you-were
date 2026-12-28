// The run step by step: what happened, said once, and under it one item for each server, with its time and a link to its line
// of the raw file.
// Like the stage it is HTML text, written by the build and again by the browser for another run.
import { escape, lineOf } from '../data/link.ts'
import type { Control, Run, RunEvent, Step } from '../data/run.ts'
import { windowOf } from '../data/window.ts'
import { alone, outcome, replay, says, seenLate, shown } from '../stage/render.ts'

// The short name of a step, for the rail.
const name: Record<Step, string> = {
  panic: 'Crash',
  second_linux: 'Second Linux',
  virtax_runs: 'virtax runs',
  machine_runs: 'Machines run',
  full_server: 'Full server',
  protected: 'Protected',
  kernel_changed: 'New kernel',
}

const nameOf = (run: Run, e: RunEvent): string =>
  seenLate(run, e) ? says(run, e) : e.step === 'machine_runs' && run.machine.of === 1 ? 'Machine runs' : name[e.step]

const id = (e: RunEvent): string => `at-${e.t_ms}-${e.server}-${e.step}`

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
  const who = (e.server === 0 ? 'Caller' : `Server ${e.server}`) + (e.machine ? `, machine ${e.machine}` : '')
  return `<li id="${id(e)}" data-step="${e.step}" data-server="${e.server}" data-t="${e.t_ms}"${e.server > 0 ? ` style="--lane:${e.server}"` : ''}>
<span class="t">${shown(e.t_ms)} ms</span>
<span class="who">${who}${alike ? '' : kind(e)}</span>
<code>${escape(e.text)}</code>
<a href="${lineOf(repo, run, e.file, e.line)}">${escape(e.file.split('/').at(-1)!)}:${e.line}</a>
</li>`
}

function step(run: Run, repo: string, events: RunEvent[], place = ''): string {
  const first = events[0]!
  // What is the same for all of them is said once.
  const alike = events.every((e) => e.kind === first.kind)
  return `<li class="step" data-step="${first.step}">${place}
<h3>${says(run, first)}${alike ? kind(first) : ''}</h3>
<ol class="events" style="--lanes:${run.servers}">
${events.map((e) => item(run, repo, e, alike)).join('\n')}
</ol>
</li>`
}

// The answers of one caller around the crash, one dash for each: the marks beside the road, seen from the side.
// Both rounds have the same scale, and their panics lie over one another.
function answers(run: Run, of: Run | Control): string {
  const { from, to, rows } = windowOf(of, run)
  const gaps = rows.slice(1).map(({ t }, i) => t - rows[i]!.t).sort((a, b) => a - b)
  const dash = gaps[Math.floor(gaps.length / 2)]! * 0.5
  const last = rows.findIndex(({ t }, i) => run === of ? t === run.silences[0]![0] : i === rows.length - 1)
  const next = rows[last + 1]
  const said = `Answers of the machine around the crash. ${shown(rows[last]!.count)} is the last one before the silence, ${next ? `and ${shown(next.count)} the next one after it` : 'and no other one comes'}.`
  return `<svg class="dashes" role="img" aria-label="${said}" viewBox="0 0 ${to - from} 1" preserveAspectRatio="none"><path d="${rows.map(({ t }) => `M${t - from} 0h${dash}v1h-${dash}z`).join('')}"/></svg>`
}

// The steps with the pause between them, where nothing happens but that no answer comes. The caller can have to wait once more after it.
// #silence and #answer open the replay there (tape.ts), and lead to these two parts when there are no scripts. Only then do the parts
// have these names: Firefox goes back to a part that the address names when the letters come, also after the page has scrolled away.
const place = (name: string): string => `<noscript><a id="${name}"></a></noscript>`

function stepsHtml(run: Run, repo: string, all: RunEvent[][]): string {
  const [, end] = run.silences.find(([a, b]) => b - a === run.pause_ms)!
  const after = all.findIndex(([e]) => e!.t_ms >= end)
  return all.map((events, i) => (i === after ? `<li class="silence">${place('silence')}<p>No answer for ${shown(run.pause_ms)} ms.</p>${run.then_ms ? `<p class="then">The next one took ${shown(run.then_ms)} ms more.</p>` : ''}</li>\n` : '') + step(run, repo, events, i === after ? place('answer') : '')).join('\n')
}

// What a small screen has no room for on the stage. It is not about this run.
export const notesHtml = (...notes: string[]): string => `<div class="notes">\n${notes.filter(Boolean).join('\n')}\n</div>`

export function roadHtml(run: Run, repo: string, has: { proof: boolean; notes: string }): string {
  const all = steps(run)
  return `<section class="road" id="run" data-repo="${escape(repo)}">
${has.notes}
<h2>Same run, event by event</h2>
<nav class="rail" aria-label="Steps of the run"><p class="replay">${replay(run)}</p><ol>
${all.map(([e]) => `<li><a href="#${id(e!)}"><span class="step-name">${nameOf(run, e!)}</span> <span class="t" data-t="${e!.t_ms}">${shown(e!.t_ms)} ms</span></a></li>`).join('\n')}
</ol></nav>
<ol class="steps">
${stepsHtml(run, repo, all)}
</ol>
<div class="close">
<p>${outcome(run)}</p>
${answers(run, run)}
<p class="alone">${alone(run.plain)}</p>
${answers(run, run.plain)}
<p class="mark-of">Each mark is one answer.${has.proof ? '<span class="ways"> <a href="evidence/">See the proof</a>, or <a href="how/">how it works</a>.</span><span class="ways"> <a href="count/">Count a test on virtual servers</a>.</span>' : ''}</p>
</div>
</section>`
}
