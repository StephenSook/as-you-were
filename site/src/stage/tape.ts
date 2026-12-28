// The hand on the time of the run. The bars and the slider over them are in the page already (render.ts). This moves the slider with the
// run, says what holds at a moment on both sides, and gives each side the line of the raw file that says so.
import { escape, lineOf } from '../data/link.ts'
import type { Control, Run } from '../data/run.ts'
import { panicOf } from '../data/window.ts'
import { mine, plainOf, shown, span } from './render.ts'

// How far a key of the keyboard goes.
const KEY_MS = 100

const pauseOf = (run: Run): [number, number] => run.silences.find(([a, b]) => b - a === run.pause_ms)!

// A link can open the replay at a moment: #silence in the middle of the longest one, #answer when it ends, and #at=4500 at a time of the
// recording in ms, as the road shows them.
export function momentOf(run: Run, hash: string): number | undefined {
  const [from, until] = pauseOf(run)
  if (hash === '#silence') return Math.round((from + until) / 2)
  if (hash === '#answer') return until
  const at = /^#at=(\d{1,9})$/.exec(hash)?.[1]
  const { lead, to } = span(run)
  return at === undefined ? undefined : Math.min(to, Math.max(lead, Number(at)))
}

// The last answer that had come by then, and whether it stays the last one.
function lastAt(of: Run | Control, t: number): { count: number; line: number; past: boolean } {
  const i = Math.max(0, of.samples.findLastIndex(([at]) => at <= t))
  const [at, count] = of.samples[i]!
  return { count, line: of.sample_lines[i]!, past: t > at && i === of.samples.length - 1 }
}

// The same moment of the round on virtax alone: so long before or after the first server crashed there.
const beside = (run: Run, t: number): number => t - panicOf(run) + panicOf(run.plain)

export function here(run: Run, t: number): string {
  const silence = run.silences.find(([a, b]) => t > a && t < b)
  return silence ? `No answer for ${shown(t - silence[0])} of ${shown(silence[1] - silence[0])} ms` : `Answer ${shown(lastAt(run, t).count)}`
}

export function there(run: Run, t: number): string {
  // Which version that is stands under it, beside its file.
  const { past } = lastAt(run.plain, beside(run, t))
  // No number of it: the two recordings began at different counts, and the larger one would look like the better one. The connection
  // itself broke later, or stayed open without an answer. These words are true for both.
  return `virtax alone: ${past ? 'no more answers' : 'still answering'}`
}

// The round, the build and the line of the raw file, for each of the two.
export function filesHtml(run: Run, repo: string, t: number): string {
  const file = (of: Run | Control, at: number): string => {
    const { line, past } = lastAt(of, at)
    return `${past ? ', its last answer' : ''}: <a href="${lineOf(repo, of, of.answers, line)}">${escape(of.folder.replace(/^.*?results\//, ''))}, ${escape(of.answers.split('/').at(-1)!)}:${line}</a>`
  }
  return `${run.sample ? 'Made-up sample. Not a run. ' : ''}My change, ${mine(run)}${file(run, t)}. ${plainOf(run.plain)}${file(run.plain, beside(run, t))}.`
}

export type Tape = {
  // Follows the run.
  show(t: number): void
  // Says what holds at a moment at which the hand has stopped the run.
  tell(t: number): void
  ready(): void
}

export function onTape(stage: HTMLElement, run: Run, repo: string, hand: { to(t: number): void; on(): void }): Tape {
  const tape = stage.querySelector<HTMLElement>('.tape')!
  const slider = tape.querySelector<HTMLInputElement>('input')!
  const [mine, plain, label] = ['.moment .here', '.moment .there', '.label'].map((part) => stage.querySelector<HTMLElement>(part)!) as [HTMLElement, HTMLElement, HTMLElement]
  const { lead, to } = span(run)

  slider.addEventListener('input', () => hand.to(Number(slider.value)))
  // The address then leads to the same moment.
  slider.addEventListener('change', () => history.replaceState(null, '', `#at=${slider.value}`))
  slider.addEventListener('keydown', (event) => {
    const way = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1 }[event.key]
    if (way === undefined) return
    event.preventDefault()
    slider.value = String(Number(slider.value) + way * KEY_MS)
    for (const name of ['input', 'change']) slider.dispatchEvent(new Event(name, { bubbles: true }))
  })
  stage.querySelector('.moment button')!.addEventListener('click', () => {
    hand.on()
    // This button has gone with its box.
    slider.focus({ preventScroll: true })
  })

  return {
    show(t) {
      tape.style.setProperty('--t', `${(((t - lead) / (to - lead)) * 100).toFixed(3)}%`)
      slider.value = String(Math.round(t))
      slider.setAttribute('aria-valuetext', here(run, Math.round(t)))
    },
    tell(t) {
      mine.textContent = here(run, t)
      plain.textContent = there(run, t)
      label.innerHTML = filesHtml(run, repo, t)
    },
    ready() {
      slider.disabled = false
    },
  }
}
