// The stage as HTML text. The build writes it into the page, and the browser writes it again for another run,
// so the page without scripts and the page with scripts hold the same words.
import type { Run, Step } from '../data/run.ts'

const words = ['no', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine']

const escape = (text: string): string =>
  text.replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]!)

export const shown = (n: number): string => n.toLocaleString('en-US')

export function headline(servers: number): string {
  if (servers === 1) return 'Crash the server. The work goes on.'
  if (servers === 2) return 'Crash both servers. The work goes on.'
  return `Crash all ${words[servers] ?? servers} servers. The work goes on.`
}

export function press(servers: number): string {
  if (servers === 1) return 'Crash it'
  if (servers === 2) return 'Crash both'
  return `Crash all ${words[servers] ?? servers}`
}

export function label(run: Run): string {
  const date = new Date(run.date_utc).toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' })
  const kind = run.real ? 'real' : 'virtual'
  const planted = run.events.some((e) => e.step === 'panic') && run.events.every((e) => e.step !== 'panic' || e.kind === 'planted crash')
  return [
    `Recorded run, ${date}, ${run.servers} ${kind} server${run.servers === 1 ? '' : 's'}, real time.`,
    planted ? `I crashed ${run.servers === 1 ? 'it' : 'them'} on purpose.` : '',
    run.virtax ? '' : 'Own small program, not virtax.',
  ].filter(Boolean).join(' ')
}

// What a server's line says after each step of the run.
export const word: Record<Step | 'start', string> = {
  start: 'Running',
  panic: 'Crashed. Memory still on.',
  second_linux: 'Second Linux woke',
  machine_runs: 'Machines run again',
  full_server: 'Full server again',
  protected: 'Protected again',
  kernel_changed: 'New kernel',
}

// How much of the run before the crash plays by itself when the page opens.
const LEAD_MS = 2000

// The part of the run that the stage plays: by itself from `lead` up to the crash, and after the press from `from` to `to`.
export function span(run: Run): { lead: number; from: number; to: number; first: number; standing: number; before: number; after: number } {
  const at = run.samples.findIndex(([t], i) => i > 0 && t - run.samples[i - 1]![0] === run.pause_ms)
  const panic = run.events.find((e) => e.step === 'panic')!.t_ms
  const from = Math.min(run.samples[at - 1]![0], panic)
  const lead = Math.max(run.samples[0]![0], from - LEAD_MS)
  const to = Math.max(run.events.at(-1)!.t_ms, Math.min(run.samples.at(-1)![0], run.samples[at]![0] + 5000))
  const countAt = (time: number) => run.samples.findLast(([t]) => t <= time)![1]
  return { lead, from, to, first: countAt(lead), standing: countAt(from), before: run.samples[at - 1]![1], after: run.samples[at]![1] }
}

const faces = (names: string[], inner = ''): string => names.map((n) => `<i class="face ${n}">${n === 'front' ? inner : ''}</i>`).join('')

function server(n: number): string {
  return `<li class="server" data-server="${n}" data-state="running">
<div class="pool"></div>
<div class="block first">${faces(['top', 'left', 'right', 'bottom', 'front'], '<span class="panic"></span>')}</div>
<div class="bar"></div>
<div class="block second">${faces(['back', 'top', 'left', 'right', 'front'])}</div>
<div class="next"></div>
<p class="word"><span class="which">Server ${n}</span> <span class="does">${word.start}</span></p>
</li>`
}

export function stageHtml(run: Run, has: { proof: boolean }): string {
  const proof = has.proof ? ' <a href="evidence/">See the proof</a>' : ''
  return `<section class="stage" id="stage" data-run="${escape(run.id)}" data-ground="running"${run.sample ? ' data-sample' : ''}>
${run.sample ? '<p class="sample-flag">Sample data. Not a run.</p>' : ''}
<p class="name">As You Were</p>
<h1>${headline(run.servers)}</h1>
<p class="count" aria-hidden="true">${shown(span(run).first)}</p>
<p class="heard">Count before the crash: ${shown(span(run).before)}. First count after: ${shown(span(run).after)}.</p>
<ol class="servers" data-servers="${run.servers}">
${Array.from({ length: run.servers }, (_, i) => server(i + 1)).join('\n')}
</ol>
<div class="act">
<button class="crash" type="button" disabled>${press(run.servers)}</button>
<p class="after">Pause: ${shown(run.pause_ms)} ms.${proof}</p>
</div>
<p class="label">${escape(label(run))}</p>
<p class="said" role="status" aria-live="polite"></p>
</section>`
}
