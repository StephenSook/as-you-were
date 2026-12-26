// The stage as HTML text. The build writes it into the page, and the browser writes it again for another run,
// so the page without scripts and the page with scripts hold the same words.
import { escape } from '../data/link.ts'
import { type Control, isRun, type Run, type RunEvent, type Step, type Tally, type Watched } from '../data/run.ts'

const words = ['no', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine']

// Whose virtax it is. Mine is named by the commit from which it was built.
export const buildOf = ({ version }: { version: string }): string => `build ${version.replace(/^vx [^+]*\+(ayw\.)?/, '')}`
export const plainOf = ({ version }: { version: string }): string => `virtax ${escape(version.replace('vx ', 'v'))} alone`

// "One real server crashes", "Three virtual servers crash together", "One of three virtual servers crashes".
export function crashOf({ servers, among = servers, real }: { servers: number; among?: number; real: boolean }): string {
  const [word, all] = [servers, among].map((n) => words[n] ?? String(n)) as [string, string]
  const kind = real ? 'real' : 'virtual'
  const many = among > servers ? ` of ${all} ${kind} servers` : ` ${kind} server${servers === 1 ? '' : 's'}`
  return `${word[0]!.toUpperCase()}${word.slice(1)}${many} ${servers === 1 ? 'crashes' : 'crash together'}`
}

export const shown = (n: number): string => n.toLocaleString('en-US')

export function headline({ servers, machine, real }: Pick<Run, 'servers' | 'machine' | 'real'>): string {
  if (servers === 1) return `A ${real ? 'real' : 'virtax'} server crashes, and its ${machine.of === 1 ? 'machine goes' : 'machines go'} on.`
  if (servers === 2) return 'Crash both servers. The work goes on.'
  return `Crash all ${words[servers] ?? servers} servers. The work goes on.`
}

export function press(servers: number): string {
  if (servers === 1) return 'Crash it'
  if (servers === 2) return 'Crash both'
  return `Crash all ${words[servers] ?? servers}`
}

// The button, and on it what it plays. The words of the crash give way to those of the answer, and this line stays.
export const pressHtml = ({ servers, sample }: Pick<Run, 'servers' | 'sample'>): string =>
  `<button class="crash" type="button" disabled>${burst}<span class="press">${press(servers)}</span>${sample ? '' : ' <small>Recorded, in real time</small>'}</button>`

// Which one of the recorded machines is shown. It is a rule from before the runs, not a choice.
export const rule = ({ machine }: Pick<Run, 'machine'>): string =>
  machine.of === 1 ? 'Shown: the first run.' : `Shown: first run, machine ${machine.n}.`

// What the large number is, and what will happen. It stands where the servers fall, so it is there only before the press.
// The second Linux is in the server that crashed: no other computer stands by.
export const intro = ({ servers, machine }: Pick<Run, 'servers' | 'machine'>): string =>
  `<span>The number: answers of one virtual machine, counted by a caller.</span> <span>When ${servers === 1 ? 'the' : 'a'} server's Linux panics, a second Linux in the same server takes over. ${machine.of === 1 ? 'The machine keeps its' : 'Its machines keep their'} memory.</span>`

// What the button says once it is pressed: which answer the caller waits for, and how long that took. At the end of the run
// the line at the foot says it, with whose answer it was.
export const waits = (run: Run): string => `Waiting for answer ${shown(span(run).after)}`
export const came = (run: Run): string => `Answer ${shown(span(run).after)} after ${shown(run.pause_ms)} ms`
export const whose = (run: Run): string =>
  `First run${run.machine.of === 1 ? '' : `, machine ${run.machine.n}`}: ${came(run).replace('A', 'a')}.`

// How it ended, over all the machines of this series, and how the same crash ended on virtax alone.
export function outcome({ machine, went_on, of, rounds }: Pick<Run, 'machine' | 'went_on' | 'of' | 'rounds'>): string {
  const all = `${shown(went_on.value)} of ${shown(of.value)}`
  return machine.of === 1 ? `It went on ${all} times.` : `${all} machines went on, in ${shown(rounds.value)} run${rounds.value === 1 ? '' : 's'}.`
}
export const alone = ({ version, went_on, of }: Pick<Control, 'version' | 'went_on' | 'of'>): string =>
  `virtax ${version.replace('vx ', 'v')} alone: ${shown(went_on.value)} of ${shown(of.value)}.`

// What did not crash with the three, and where the caller of the real one was.
export const fourth = 'A fourth, with the shared storage, stays up.'
export const near = ({ text }: NonNullable<Run['caller']>): string => `The caller was another server ${text}.`

export function label(run: Run, which = rule(run)): string {
  // The band above can be cut off a picture. This line then still says what the numbers are.
  if (run.sample) return `Made-up sample of ${run.servers} server${run.servers === 1 ? '' : 's'}. Not a run.`
  const date = new Date(run.date_utc).toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' })
  const kind = run.real ? 'real' : 'virtual'
  const maker = /AMD|Intel/.exec(run.cpu)?.[0]
  const planted = run.events.some((e) => e.step === 'panic') && run.events.every((e) => e.step !== 'panic' || e.kind === 'planted crash')
  return [
    `Recorded run, ${date}, ${run.servers} ${kind} server${run.servers === 1 ? '' : 's'}${maker ? ` on ${maker}` : ''}.`,
    planted ? `I crashed ${run.servers === 1 ? 'it' : 'them'} on purpose.` : '',
    run.storage ? fourth : '',
    run.caller ? near(run.caller) : '',
    which,
  ].filter(Boolean).join(' ')
}

// With one more sentence the line is too long for a phone. The style sheet leaves these words out there.
export const labelHtml = (run: Run, which?: string): string => {
  const text = escape(label(run, which))
  return run.storage || run.caller ? text.replace(' on purpose', '<span class="spare">$&</span>') : text
}

// What a server's line says after each step of the run.
export const word: Record<Step | 'start', string> = {
  start: 'Running',
  panic: 'Crashed. Memory still on.',
  second_linux: 'Second Linux woke',
  // Of a server that has no machine.
  virtax_runs: 'virtax runs again',
  machine_runs: 'Machines run again',
  full_server: 'Full server again',
  protected: 'Protected again',
  kernel_changed: 'New kernel',
}

export const wordOf = ({ machine }: Pick<Run, 'machine'>, step: Step | 'start'): string =>
  step === 'machine_runs' && machine.of === 1 ? 'The machine runs again' : word[step]

// The second Linux can be seen from outside only after the machines run on it: then it did not wake just now.
export const seenLate = (run: Pick<Run, 'events'>, e: RunEvent): boolean =>
  e.step === 'second_linux' && run.events.some((other) => other.step === 'machine_runs' && other.t_ms < e.t_ms && [0, e.server].includes(other.server))

// What an event says. In the same way virtax runs on a server from some moment before the one at which it was seen.
export const says = (run: Pick<Run, 'events' | 'machine'>, e: RunEvent): string =>
  seenLate(run, e) ? 'Second Linux seen' : e.step === 'virtax_runs' ? 'virtax seen running' : wordOf(run, e.step)

// The place of the first answer after the longest silence, among the answers.
export const comeback = (run: Pick<Run, 'samples' | 'silences' | 'pause_ms'>): number => {
  const [from, to] = run.silences.find(([a, b]) => b - a === run.pause_ms)!
  return run.samples.findIndex(([t], i) => t === to && run.samples[i - 1]?.[0] === from)
}

// How much of the run before the crash plays by itself when the page opens.
const LEAD_MS = 2000

// The part of the run that the stage plays: by itself from `lead` up to the crash, and after the press from `from` to `to`.
export function span(run: Run): { lead: number; from: number; to: number; first: number; standing: number; before: number; after: number; last: number } {
  const at = comeback(run)
  const panic = run.events.find((e) => e.step === 'panic')!.t_ms
  // The press comes before all of it. A panic has the time at which it was asked for, and answers can come after that.
  const from = Math.max(run.samples[0]![0], Math.min(run.samples[at - 1]![0], panic - 1))
  const lead = Math.max(run.samples[0]![0], from - LEAD_MS)
  // To the last answer, as the road does, so that both end with the same number.
  const to = Math.max(run.events.at(-1)!.t_ms, run.samples.at(-1)![0])
  const countAt = (time: number) => run.samples.findLast(([t]) => t <= time)![1]
  return { lead, from, to, first: countAt(lead), standing: countAt(from), before: run.samples[at - 1]![1], after: run.samples[at]![1], last: countAt(to) }
}

// The faces of a box, for the style sheet to fold together. A name can carry what stands on that face.
const box = (faces: Record<string, string>): string =>
  Object.entries(faces).map(([name, inner]) => `<i class="face ${name}">${inner}</i>`).join('')

// Where the ground breaks under a fallen server, seen from above. The server lies on the empty middle.
const cracks =
  '<svg class="crack" aria-hidden="true" viewBox="0 0 200 200" preserveAspectRatio="none"><path d="M52 34 38 38 27 31 8 40 26 35 37 43 52 41ZM52 78 41 84 33 81 14 92 0 88 14 95 34 86 40 90 52 87ZM52 118 40 126 36 133.9 18 140.5 14 149.8 21 142.5 40 136.6 45 128.6 58 124ZM66 128.6 64 139.2 54 145.8 58 157.7 48 169.6 61 157.7 58 147.1 69 141.2 74 128.6ZM98 128.6 101 137.9 94 144.5 100 155 97 144.5 105 138.5 105 128.6ZM126 128.6 128 136.6 140 143.8 136 153.7 150 165.6 141 153.7 144 142.5 134 135.2 133 128.6ZM148 124 160 130 164 137.9 182 141.8 192 152.4 185 139.9 168 135.9 165 128 148 116ZM148 84 164 90 176 84 198 92 176 80 164 85 148 76ZM148 40 160 34 176 40 190 28 175 36 160 30 148 33Z"/></svg>'

// The front of a server is a frame around the memory: a post on each side with three drives and a grille, and a lintel.
// It is made of parts. A hole cut into one plate costs the browser a quarter of a second when the plate is seen from its edge.
const post = '<i class="post"><i class="bay"></i><i class="bay"></i><i class="bay"></i><i class="grille"></i></i>'
const front = `<i class="lintel"></i>${post}${post}`
// The second Linux is the same machine with a plainer face: long slots, and one lamp.
const plain = '<i class="lintel"></i><i class="post"><i class="vents"></i></i><i class="post"><i class="vents"></i></i><i class="lamp"></i>'

// The comma of the count hangs down before the beam. The words of a server stand beside it: on the left of their part of the
// beam, or on the right when the comma is on the left.
function side(n: number, servers: number, digits: number): 'left' | 'right' {
  // A comma is about half as wide as a digit.
  const commas = Math.floor((digits - 1) / 3)
  const all = digits + commas / 2
  const places = Array.from({ length: commas }, (_, i) => (digits - 3 * (i + 1) + (commas - 1 - i) / 2 + 0.25) / all)
  const beam = servers === 1 ? ONE_BEAM : servers
  const from = ((beam - servers) / 2 + n - 1) / beam
  return places.some((at) => at > from && at < from + 0.5 / beam) ? 'right' : 'left'
}

function server(n: number, servers: number, digits: number): string {
  return `<li class="server" data-server="${n}" data-state="running" data-side="${side(n, servers, digits)}">
<div class="floor"><i class="shade"></i><i class="under"></i>${cracks}</div>
<div class="bar"></div>
<div class="block second">${box({ left: '', right: '', front: `<i class="rise">${plain}</i>`, top: '<i class="slits"></i>' })}</div>
<div class="next">${box({ top: '', left: '', right: '', front: '' })}</div>
<div class="block first">${box({ front, left: '', right: '', top: '<i class="slits"></i>', back: '<span class="panic"></span>' })}</div>
<p class="word"><span class="which">Server ${n}</span> <span class="does">${word.start}</span></p>
</li>`
}

// The beam over one server is so many times as long as the way from one server to the next, as room.css says too.
const ONE_BEAM = 1.9

// The digits stand in space: behind the count stand copies of it, drawn by the style sheet from data-n.
const DEPTH = 7

// The mark is the three memories.
const mark = '<svg class="mark" viewBox="0 0 39 26" aria-hidden="true"><path fill="currentColor" d="M0 26 9 0h7L7 26zM11.5 26l9-26h7l-9 26zM23 26 32 0h7l-9 26z"/></svg>'
const burst = '<svg viewBox="0 0 32 32" aria-hidden="true"><path fill="var(--coral)" d="m16 0 3 8 8-3-3 8 8 3-8 3 3 8-8-3-3 8-3-8-8 3 3-8-8-3 8-3-3-8 8 3z"/></svg>'
const arrow = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3v17M4.5 12.5l7.5 7.5 7.5-7.5" stroke="currentColor" stroke-width="2.5" fill="none"/></svg>'

// The way to the first crash of a real server, and from there back to the first run. Both are in the page, and the style sheet
// shows the one that leads away from what is there. Without scripts the page has no other run to play, but the proof shows it.
export function alsoHtml(series: (Run | Tally)[], watched?: Watched): string {
  const runs = series.filter(isRun)
  const [first, real] = [runs[0]!, runs.find((run) => run.real)]
  if (!real || first.real) return ''
  // The same crash was played once more with a later build. Then the count and the waits are of that one.
  const later: Run | Tally = series.find((one) => !isRun(one) && one.like === real.id) ?? real
  // A phone has no room for the words that are said by the rest.
  const spare = (text: string): string => `<span class="spare"> ${text}</span>`
  // The count can be of a series without a film. What a visitor can play is the run beside it.
  const link = (kind: string, href: string, { id }: Run | Tally, film: Run, said: string): string =>
    `<a class="${kind}" href="${href}" data-tally="${id}" data-film="${film.id}">${said}</a>`
  const count = ({ went_on, of }: Pick<Run, 'went_on' | 'of'>): string => `${shown(went_on.value)} of ${shown(of.value)}`
  // Each of these is one line where the screen is wide enough.
  const lines = (...all: string[]): string => all.map((one) => `<span class="where">${one}</span>`).join(' ')
  // Beside the headline there is room for the whole pair: how long the caller waited, and the same crash with virtax alone.
  // Seconds were rounded by the judges, so nothing can be said to be the most.
  const [least, most] = ['shortest' in later ? later.shortest : undefined, later.longest]
  const exact = [least, most].every((one) => !one?.text.startsWith('about '))
  const wait = most && `silent for ${exact && least && least.ms < most.ms ? `${shown(least.ms)} to ` : ''}${escape(most.text)}${exact && !(least && least.ms < most.ms) ? ' at most' : ''}.`
  const { anew } = real.plain
  const [soon, late] = [anew?.least, anew?.most].map((one) => shown(Math.round((one?.ms ?? 0) / 1000)))
  const plain = anew
    ? [`virtax alone: ${count(real.plain)}, connection`, `lost, a new one after ${soon === late ? '' : `${soon} to `}${late} s`]
    : [alone(real.plain).replace(/\.$/, '')]
  const times = `Real server: ${count(later)} ${real.machine.of === 1 ? 'times' : 'machines'}`
  const pair = `${lines(`${times}<span class="against">${wait ? ',' : '.'}</span>`)}<span class="against"> ${lines(...(wait ? [wait] : []), ...plain)}</span>`
  const all = first.servers === 1 ? 'One virtual server' : `${first.servers === 2 ? 'Both' : `All ${words[first.servers] ?? first.servers}`}${spare('servers')}`
  const back = `${lines(`${all}:`)} ${count(first)}${first.machine.of === 1 ? ' times' : spare('machines')}`
  // Under it, where the screen is wide enough. On the others a line of its own lies under the stage.
  const kubernetes = watched ? `<a class="to-kubernetes" href="evidence/#${watched.id}">${lines('Kubernetes on virtual servers:', 'no change of a node or a pod', `in ${often(watched)}. virtax alone: ${often(watched.plain)}`)}</a>` : ''
  return `<p class="also">${link('to-real', `evidence/#${real.id}`, later, real, pair)}${link('to-first', './', first, first, back)}${kubernetes}</p>`
}

const often = ({ unchanged, of }: Pick<Watched, 'unchanged' | 'of'>): string => `${shown(unchanged.value)} of ${shown(of.value)}`

// The same in two lines, for the screens that have no room beside the headline.
export const watchedHtml = (watched: Watched): string =>
  `<p class="watched"><a href="evidence/#${watched.id}"><span>Kubernetes on virtual servers: no change of a node or a pod</span> <span>in ${often(watched)}. virtax alone: ${often(watched.plain)}</span></a></p>`

// A single button lets even the shortest part of the strip be read at leisure after the answer.
function recoveryHtml({ recovery }: Run): string {
  if (!recovery) return ''
  const strip = recovery.map(({ min_ms, max_ms }) => `<i style="flex-grow:${(min_ms + max_ms) / 2}"></i>`).join('')
  return `<button class="recovery" type="button" hidden disabled aria-hidden="true" aria-description="Press to see each step. Use the arrow keys to go back and forth.">
<span class="wait"></span><span class="part"></span>
<span class="strip" aria-hidden="true">${strip}</span>
</button>`
}

export function stageHtml(run: Run, has: { proof: boolean; also: string }): string {
  // A phone has no room for the second way here. The end of the road has it too.
  const proof = has.proof ? ' <a href="evidence/">See the proof</a><span class="spare">, or <a href="count/">count a hundred crashes</a></span>' : ''
  const { first, last, before, after } = span(run)
  // The number fills its beam at one height, whatever its length: the style sheet picks the width of the digits.
  const digits = String(last).length
  return `<section class="stage" id="stage" data-run="${escape(run.id)}" data-servers="${run.servers}"${run.real ? ' data-real' : ''}${run.sample ? ' data-sample' : ''}>
${run.sample ? '<p class="sample-flag">Sample data. Not a run.</p>' : ''}
<p class="name">${mark}<span>As</span> <span>You</span> <span>Were</span></p>
<h1>${headline(run).replace(/([.,]) /, '$1 <br>')}</h1>
<p class="heard">Count before the crash: ${shown(before)}. First count after: ${shown(after)}.</p>
<div class="view"><div class="room" data-servers="${run.servers}" style="--n:${run.servers}">
<div class="load" style="--digits:${digits};--commas:${Math.floor((digits - 1) / 3)}">
<div class="number">
<p class="count" aria-hidden="true">${shown(first)}</p>
${`<i class="deep" data-n="${shown(first)}" aria-hidden="true"></i>`.repeat(DEPTH)}
</div>
<div class="beam">${box({ top: '', left: '', right: '', front: recoveryHtml(run) })}</div>
</div>
<ol class="servers">
${Array.from({ length: run.servers }, (_, i) => server(i + 1, run.servers, digits)).join('\n')}
</ol>
</div></div>
<p class="intro">${intro(run)}</p>
<div class="act">
${pressHtml(run)}
<p class="after">${outcome(run)} <span class="alone">${alone(run.plain)}${proof}</span></p>
</div>
<p class="label">${labelHtml(run)}</p>
${has.also}
<a class="down" href="#run" aria-label="Same run, event by event">${arrow}</a>
<p class="said" role="status" aria-live="polite"></p>
${run.recovery ? '<div class="heard" role="log" aria-label="During the silence" aria-live="polite" aria-relevant="additions"></div>' : ''}
</section>`
}
