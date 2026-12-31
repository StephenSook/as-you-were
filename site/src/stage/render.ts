// The stage as HTML text. The build writes it into the page, and the browser writes it again for another run,
// so the page without scripts and the page with scripts hold the same words.
import { escape } from '../data/link.ts'
import { type Kernel, kernelShort } from '../data/kernels.ts'
import { buildIn } from '../data/release.ts'
import type { Control, Loads, Long, Run, RunEvent, Step } from '../data/run.ts'
import type { HandedIn } from '../data/handed.ts'
import { panicOf } from '../data/window.ts'

export const words = ['no', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine']

// Whose virtax it is. Mine is named by the commit from which it was built.
export const buildOf = (run: { version: string }): string => `build ${buildIn(run)}`
export const plainOf = ({ version }: { version: string }): string => `virtax ${escape(version.replace('vx ', 'v'))} alone`

// "One real server crashes", "Three virtual servers crash together", "One of three virtual servers crashes".
export function crashOf({ servers, among = servers, real }: { servers: number; among?: number; real: boolean }): string {
  const [word, all] = [servers, among].map((n) => words[n] ?? String(n)) as [string, string]
  const kind = real ? 'real' : 'virtual'
  const many = among > servers ? ` of ${all} ${kind} servers` : ` ${kind} server${servers === 1 ? '' : 's'}`
  return `${word[0]!.toUpperCase()}${word.slice(1)}${many} ${servers === 1 ? 'crashes' : 'crash together'}`
}

export const shown = (n: number): string => n.toLocaleString('en-US')

// How many machines ran on the one server, also when the judges looked at one of them.
const onServer = ({ servers, machine, on_server }: Pick<Run, 'servers' | 'machine' | 'on_server'>): number =>
  servers === 1 ? Math.max(machine.of, on_server?.value ?? 1) : 1

export function headline(run: Pick<Run, 'servers' | 'machine' | 'on_server' | 'real'>): string {
  const { servers, real } = run
  if (servers === 1) return `A ${real ? 'real' : 'virtax'} server crashes, and its ${onServer(run) === 1 ? 'machine goes' : 'machines go'} on.`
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
  `<button class="crash" type="button" disabled>${burst}<span class="press">${press(servers)}</span>${sample ? '' : ' <small>Recorded, at real speed</small>'}</button>`

// The server on which a machine ran again after the crash.
const homeOf = ({ events }: Pick<Run, 'events'>, machine: number): number | undefined =>
  events.find((e) => e.step === 'machine_runs' && e.machine === machine)?.server

// A server that has no machine. Without a word of any server about its machines nothing is known of that.
export const bare = ({ events }: Pick<Run, 'events'>, server: number): boolean => {
  const homes = events.flatMap((e) => (e.step === 'machine_runs' && e.server > 0 ? [e.server] : []))
  return homes.length > 0 && !homes.includes(server)
}

// Which one of the recorded runs and machines is shown, and of which build of mine. It is a rule from before the runs, not a choice.
// Trials came before the counted ones, and a build from before the one that is handed in is not the one that a visitor would install.
type Shown = Pick<Run, 'machine' | 'version' | 'events' | 'earlier'>
export const mine = (run: Pick<Run, 'version' | 'earlier'>): string => (run.earlier ? `an earlier build, ${buildIn(run)}` : buildOf(run))
const which = (run: Shown): string => {
  const { of, n } = run.machine
  const home = homeOf(run, n)
  return `first counted run of ${mine(run)}${of === 1 ? '' : `, machine ${n}${home ? `, on Server ${home}` : ''}`}`
}
export const rule = (run: Shown): string => `Shown: ${run.machine.of === 1 ? 'the ' : ''}${which(run)}.`

// What the large number is, and what will happen. It stands where the servers fall, so it is there only before the press.
// The second Linux is in the server that crashed: no other computer stands by. Four lines on a phone of 320 px, also with the wider
// letters of another system: the shortest words that still say all of it.
export function intro(run: Pick<Run, 'servers' | 'machine' | 'on_server'>): string {
  const all = onServer(run)
  const [whose, when, keep] = all > 1
    ? [`one of its ${words[all] ?? shown(all)} machines`, 'its', 'The machines keep their']
    : run.servers === 1 ? ['one virtual machine', "the server's", 'The machine keeps its'] : ['one virtual machine', "a server's", 'Its machines keep their']
  return `<span>The number: answers of ${whose}, counted by a caller.</span> <span>If ${when} Linux panics, a second Linux in ${all > 1 ? 'the' : 'that'} server takes over. ${keep} memory.</span>`
}

// What the button says once it is pressed: which answer the caller waits for, and how long that took. At the end of the run
// the line at the foot says it, with whose answer it was.
export const waits = (run: Run): string => `Waiting for answer ${shown(span(run).after)}`
export const came = (run: Run): string => `Answer ${shown(span(run).after)} after ${shown(run.pause_ms)} ms`
export const whose = (run: Run): string => `${which(run).replace('f', 'F')}: ${came(run).replace('A', 'a')}.`

// How it ended, over all the machines of this series, and how the same crash ended on virtax alone.
export function outcome({ machine, went_on, of, rounds, earlier }: Pick<Run, 'machine' | 'went_on' | 'of' | 'rounds'> & Partial<Pick<Run, 'earlier'>>): string {
  const all = `${shown(went_on.value)} of ${shown(of.value)}`
  // Here one machine of each crash was judged, also where more of them were on the server and went on. So the crashes are counted.
  if (machine.of === 1) return earlier ? `An earlier build: ${all} went on.` : `The work went on in ${all} crash${of.value === 1 ? '' : 'es'}.`
  return `${all} machines went on, in ${shown(rounds.value)} run${rounds.value === 1 ? '' : 's'}.`
}
export const alone = ({ version, went_on, of }: Pick<Control, 'version' | 'went_on' | 'of'>): string =>
  `virtax ${version.replace('vx ', 'v')} alone: ${shown(went_on.value)} of ${shown(of.value)}.`

// What did not crash with the three, and where the caller of the real one was. The same one asked the machine on virtax alone.
export const fourth = 'A fourth, with the shared storage, stays up.'
export const near = ({ text }: NonNullable<Run['caller']>, both: boolean): string =>
  both ? `The caller, another server ${text}, measured both: my change and virtax alone.` : `The caller was another server ${text}.`

export const dayOf = ({ date_utc }: Pick<Control, 'date_utc'>, year?: 'numeric'): string =>
  new Date(date_utc).toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year, timeZone: 'UTC' })
// Both sides are the same crash, and need not have been on the same computer.
export const apart = ({ cpu, plain }: Pick<Run, 'cpu' | 'plain'>): boolean => cpu !== plain.cpu

export function label(run: Run, shows = rule(run)): string {
  // The band above can be cut off a picture. This line then still says what the numbers are.
  if (run.sample) return `Made-up sample of ${run.servers} server${run.servers === 1 ? '' : 's'}. Not a run.`
  const kind = run.real ? 'real' : 'virtual'
  const maker = /AMD|Intel/.exec(run.cpu)?.[0]
  const planted = run.events.some((e) => e.step === 'panic') && run.events.every((e) => e.step !== 'panic' || e.kind === 'planted crash')
  return [
    `Recorded run, ${dayOf(run, 'numeric')}, ${run.servers} ${kind} server${run.servers === 1 ? '' : 's'}${maker ? ` on ${maker}` : ''}.`,
    planted ? `I crashed ${run.servers === 1 ? 'it' : 'them'} on purpose.` : '',
    run.storage ? fourth : '',
    run.plain && (apart(run) || dayOf(run.plain) !== dayOf(run)) ? `virtax alone ran on ${dayOf(run.plain)}${apart(run) ? ', on another computer' : ''}.` : '',
    run.caller ? near(run.caller, !!run.plain?.same) : '',
    shows,
  ].filter(Boolean).join(' ')
}

// With one more sentence the line is too long for a phone. The style sheet leaves these words out there: "Recorded 25 December,
// 3 virtual servers. A fourth stays up." The headline and the button say that the crash was ordered.
export const labelHtml = (run: Run, repo: string, shows?: string): string => {
  const text = escape(label(run, shows)).replace(/first counted run/i, `<a href="${escape(`${repo}/tree/${run.kept}/${run.folder}`)}">$&</a>`)
  if (!run.storage && !run.caller) return text
  return [/ run,/, / \d{4}(?=,)/, /(?: on \w+)?\. I crashed \w+ on purpose/, /, with the shared storage,/].reduce((all, words) => all.replace(words, '<span class="spare">$&</span>'), text)
    .replace(/machine \d+,/, '<span class="whole">$&</span>')
    .replace(/ virtax alone ran on [^.]+\./, '<span class="far">$&</span>')
    .replace(/(?<=another server)( in [^,.]+)(, measured both)(: [^.]+)/, '<span class="far">$1</span>$2<span class="far">$3</span>')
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
// The same for one server: no memory of a machine stands in a bare one.
export const wordAt = (run: Pick<Run, 'machine' | 'events'>, step: Step | 'start', server: number): string =>
  step === 'panic' && bare(run, server) ? 'Crashed. No machine here.' : wordOf(run, step)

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

// The result can be read so long after the work went on. The replay goes on behind it.
const RESULT_MS = 1500

// The part of the run that the stage plays: by itself from `lead` up to the crash, and after the press from `from` to `to`, with the
// result from `told` on.
export function span(run: Run): { lead: number; from: number; to: number; told: number; first: number; standing: number; before: number; after: number; last: number } {
  const at = comeback(run)
  const panic = run.events.find((e) => e.step === 'panic')!.t_ms
  // The press comes before all of it. Answers can still come after the panic: the processor that writes its lines stops the others only
  // afterwards.
  const from = Math.max(run.samples[0]![0], Math.min(run.samples[at - 1]![0], panic - 1))
  const lead = Math.max(run.samples[0]![0], from - LEAD_MS)
  // To the last answer, as the road does, so that both end with the same number.
  const to = Math.max(run.events.at(-1)!.t_ms, run.samples.at(-1)![0])
  const countAt = (time: number) => run.samples.findLast(([t]) => t <= time)![1]
  // Of several servers the last one counts: the result is not said over one whose machines are still down.
  const back = Math.max(run.samples[at]![0], ...run.events.filter((e) => e.step === 'machine_runs').map((e) => e.t_ms))
  const told = Math.min(to, back + RESULT_MS)
  return { lead, from, to, told, first: countAt(lead), standing: countAt(from), before: run.samples[at - 1]![1], after: run.samples[at]![1], last: countAt(to) }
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

function server(run: Run, n: number, digits: number): string {
  const { servers } = run
  return `<li class="server" data-server="${n}" data-state="running" data-side="${side(n, servers, digits)}">
<div class="floor"><i class="shade"></i><i class="under"></i>${cracks}</div>
${bare(run, n) ? '' : '<div class="bar"></div>\n'}<div class="block second">${box({ left: '', right: '', front: `<i class="rise">${plain}</i>`, top: '<i class="slits"></i>' })}</div>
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
export const mark = '<svg class="mark" viewBox="0 0 39 26" aria-hidden="true"><path fill="currentColor" d="M0 26 9 0h7L7 26zM11.5 26l9-26h7l-9 26zM23 26 32 0h7l-9 26z"/></svg>'
// What it is, in small letters at its name, and the ways to how it works and to its code. A phone has room for the first part of the
// words and for the code. There the end of the road leads to the other page.
const about = (repo: string): string =>
  `<p class="about"><span>a change to virtax<span class="spare">,</span></span> <span class="spare">which runs virtual machines</span> <a class="how" href="how/">How it works</a> <a href="${escape(repo)}">Code</a></p>`
const burst = '<svg viewBox="0 0 32 32" aria-hidden="true"><path fill="var(--coral)" d="m16 0 3 8 8-3-3 8 8 3-8 3 3 8-8-3-3 8-3-8-8 3 3-8-8-3 8-3-3-8 8 3z"/></svg>'
const arrow = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3v17M4.5 12.5l7.5 7.5 7.5-7.5" stroke="currentColor" stroke-width="2.5" fill="none"/></svg>'

// The second button: from the real server to the first crash of virtual ones, and from those to the real one. Both ways are in the
// page, and the style sheet shows the one that leads away from what is there. Without scripts the page has no other run to play than
// the first, but the proof shows it. It says what that run is, and no count: that one comes at the end of the run.
export function otherHtml(runs: Run[]): string {
  const [real, virtual] = [runs.find((run) => run.real), runs.find((run) => !run.real)]
  if (!real || !virtual) return ''
  // Three rows beside the first button, and one under it.
  const way = (kind: string, { id, sample }: Run, crash: string, servers: string): string =>
    `<a class="${kind}" href="${id === runs[0]!.id ? './' : `evidence/#${id}`}" data-film="${id}"><span>${crash}</span> <span>${servers}${sample ? '' : ','}</span>${sample ? '' : ' <span>recorded</span>'}</a>`
  const many = [`A crash of ${words[virtual.servers] ?? virtual.servers}`, `virtual server${virtual.servers === 1 ? '' : 's'}`] as const
  return `<p class="other">${way('to-real', real, 'A crash of the', 'real server')}${way('to-virtual', virtual, ...many)}</p>`
}

// "four loads"
export const loadsOf = ({ each }: Loads): string => `${words[each.length] ?? each.length} load${each.length === 1 ? '' : 's'}`

// "100 of 100 crashes of a real server: the machine went on"
export const wentOn = ({ went_on, of, real }: Pick<Long, 'went_on' | 'of' | 'real'>): [string, string, string] =>
  [`${shown(went_on.value)} of ${shown(of.value)} crash${of.value === 1 ? '' : 'es'}`, `of a ${real ? 'real' : 'virtual'} server:`, 'the machine went on']

// How the build that is handed in did, or else the count of the long series: beside the headline of a wide screen. The others have it in two
// lines under the stage.
const share = ({ value, n }: { value: number; n: number }): string => `${shown(value)} of ${shown(n)}`
const held = ({ rounds, third, ways }: HandedIn): [string, string, string] =>
  [`held ${share(rounds)} and`, `${share(third)} rounds,`, `and ${share(ways)} crashes`]
export function alsoHtml(long: Long, handed: HandedIn | null = null): string {
  if (handed) return `<p class="also"><a href="evidence/#handed-in">${['The build I hand in', ...held(handed)].map((row) => `<span>${row}</span>`).join(' ')}</a></p>`
  const [often, where, what] = wentOn(long)
  return `<p class="also"><a href="evidence/#${long.id}" data-tally="${long.id}"><span>${often}</span> <span>${where}</span> <span>${what},</span> <span>under ${loadsOf(long.loads)}</span></a></p>`
}
// A phone has no corner. There the same stands right under the headline, in one line.
export const handedHtml = (handed: HandedIn | null): string => {
  if (!handed) return ''
  return `<p class="handed"><a href="evidence/#handed-in">My entry: ${share(handed.rounds)} and ${share(handed.third)} rounds, ${share(handed.ways)} crashes</a></p>`
}
export function hundredHtml(long: Long, handed: HandedIn | null = null): string {
  if (handed) {
    const [trial, third, ways] = held(handed)
    return `<p class="hundred"><a href="evidence/#handed-in"><span>The build I hand in ${trial}</span> <span>${third} ${ways}</span></a></p>`
  }
  const [often, where, what] = wentOn(long)
  return `<p class="hundred"><a href="evidence/#${long.id}" data-tally="${long.id}"><span>${often} ${where}</span> <span>${what}, under ${loadsOf(long.loads)}</span></a></p>`
}

// It is said beside the bars at every moment, and on the road at the steps.
export const replay = ({ sample }: Pick<Run, 'sample'>): string => (sample ? 'A replay of a made-up sample, not a run.' : 'A replay of a recorded run, not a live machine.')

// The answers of both rounds as bars, one under the other, with the crashes at one place. Where a bar is empty no answer came.
// Without scripts they are a picture. With them a slider lies over them, and moves the run. Who wants a live machine finds the way to one
// here. It stands after the button for the keyboard, and has room on every screen.
function tapeHtml(run: Run): string {
  const { lead, to } = span(run)
  // The bar ends where the caller waited for an answer. Where it only took its time before it asked again, no answer was missing.
  const bar = (of: Run | Control, silences: Run['silences']): string => {
    const late = panicOf(of) - panicOf(run)
    const times = of.samples.map(([t]) => t - late).filter((t) => t >= lead && t <= to)
    const parts: [number, number][] = []
    for (const t of times) {
      const last = parts.at(-1)
      if (last && !silences.some(([, until]) => until === t)) last[1] = t
      else parts.push([t, t])
    }
    // One answer alone still is a mark that can be seen.
    const least = (to - lead) / 200
    return `<div class="lane"><svg viewBox="0 0 ${to - lead} 1" preserveAspectRatio="none"><path d="${parts.map(([a, b]) => `M${a - lead} 0h${Math.max(least, b - a)}v1H${a - lead}z`).join('')}"/></svg></div>`
  }
  const said = `Answers around the crash. With my change they come again after ${shown(run.pause_ms)} ms. With virtax alone no other one comes in this time.`
  return `<div class="tape">
<p class="replay">${replay(run).replace('live machine', '<a href="live/">$&</a>')}</p>
<p class="key" aria-hidden="true"><span>answers</span> <span>crash</span></p>
<div class="sides" role="img" aria-label="${said}" style="--at:${((panicOf(run) - lead) / (to - lead)).toFixed(5)}"><span>My change</span>${bar(run, run.silences)}<span>virtax alone</span>${bar(run.plain, [])}<i></i></div>
<input type="range" min="${lead}" max="${to}" step="1" value="${to}" aria-label="Moment of the run" disabled>
</div>`
}

// A single button lets even the shortest part of the strip be read at leisure after the answer.
function recoveryHtml({ recovery }: Run): string {
  if (!recovery) return ''
  const strip = recovery.map(({ min_ms, max_ms }) => `<i style="flex-grow:${(min_ms + max_ms) / 2}"></i>`).join('')
  return `<button class="recovery" type="button" hidden disabled aria-hidden="true" aria-description="Press to see each step. Use the arrow keys to go back and forth.">
<span class="wait"></span><span class="part"></span>
<span class="strip" aria-hidden="true">${strip}</span>
</button>`
}

// What the owner of a server asks first. Beside the button of a wide screen it stands with its limit.
export const kernelHtml = (kernels: Kernel[]): string =>
  `<p class="kernel"><span>No custom kernel: the server keeps its Ubuntu kernel,</span> <span>and the second Linux starts from that same kernel file.</span> <a href="evidence/#limits">${kernelShort(kernels)}</a></p>`

// Under the stage of the others there is room for one line. The limit is behind it.
export const kernelNote = '<p class="kernel"><a href="evidence/#limits">No custom kernel: the server keeps its Ubuntu kernel.</a></p>'

// The result, and the button that plays the crash once more. A phone has both in more rows, and no room for the version.
function afterHtml(run: Run, proof: string): string {
  const result = outcome(run).replace(/ in (?=\d)|[,:] /, '$&<br>')
  const plain = alone(run.plain).replace(/ v[\d.]+/, '<span class="version">$&</span>')
  const again = `${press(run.servers)} again`.replace(/^\w+ \w+ /, '$&<br>')
  return `<div class="after"><p>${result} <span class="alone">${plain}${proof}</span></p> <button class="again" type="button">${again}</button></div>`
}

export function stageHtml(run: Run, repo: string, has: { proof: boolean; kernel: string; other: string; also: string; handed: string }): string {
  // A phone has no room for the second way here. The end of the road has it too.
  const proof = has.proof ? ' <a href="evidence/">See the proof</a><span class="spare">, or <a href="count/">count a test on virtual servers</a></span>' : ''
  const { first, last, before, after } = span(run)
  // The number fills its beam at one height, whatever its length: the style sheet picks the width of the digits.
  const digits = String(last).length
  return `<section class="stage" id="stage" data-run="${escape(run.id)}" data-servers="${run.servers}"${run.real ? ' data-real' : ''}${run.sample ? ' data-sample' : ''}>
${run.sample ? '<p class="sample-flag">Sample data. Not a run.</p>' : ''}
<p class="name">${mark}<span>As</span> <span>You</span> <span>Were</span></p>
${about(repo)}
<h1>${headline(run).replace(/([.,]) /, '$1 <br>')}</h1>
${has.handed}
<p class="heard">Last count before the silence: ${shown(before)}. First count after: ${shown(after)}.</p>
<div class="view"><div class="room" data-servers="${run.servers}" style="--n:${run.servers}">
<div class="load" style="--digits:${digits};--commas:${Math.floor((digits - 1) / 3)}">
<div class="number">
<p class="count" aria-hidden="true">${shown(first)}</p>
${`<i class="deep" data-n="${shown(first)}" aria-hidden="true"></i>`.repeat(DEPTH)}
</div>
<div class="beam">${box({ top: '', left: '', right: '', front: recoveryHtml(run) })}</div>
</div>
<ol class="servers">
${Array.from({ length: run.servers }, (_, i) => server(run, i + 1, digits)).join('\n')}
</ol>
</div></div>
<p class="intro">${intro(run)}</p>
<div class="act">
${pressHtml(run)}
<div class="moment"><p><span class="here"></span> <span class="there"></span></p> <button type="button"><span>Play on</span></button></div>
${afterHtml(run, proof)}
${has.kernel}
${has.other}
</div>
${tapeHtml(run)}
<p class="label">${labelHtml(run, repo)}</p>
${has.also}
<a class="down" href="#run" aria-label="Same run, event by event">${arrow}</a>
<p class="said" role="status" aria-live="polite"></p>
${run.recovery ? '<div class="heard" role="log" aria-label="During the silence" aria-live="polite" aria-relevant="additions"></div>' : ''}
</section>`
}
