// Lays the run on the ground in front of the servers. Down the road is later. Each server has a lane, and the rule over its
// item lies at its own time. The dashes beside the lanes are the answers that the caller got, one dash for each. In the
// pause there are none, and in the middle of it lie the words that say how long it was.
// The road has one scale: so many pixels for a millisecond. Between its heading and the crash hardly any time goes by. Where the items of a step need more room it gets longer, and a
// long time in which nothing happens but the count gets shorter.
import type { Run } from '../data/run.ts'
import { comeback, span } from '../stage/render.ts'

export type Way = {
  // For each step: where its statement begins, where its first and its last rule lie, and where its last word ends.
  steps: { el: HTMLElement; top: number; rule: number; last: number; end: number }[]
  // The notes before the heading, the statements, the items, the words in the pause and the closing line, each with its place.
  // It fades when its top comes to the servers, or when another place does.
  parts: { el: HTMLElement; top: number; end: number; fades?: number }[]
  end: number
  // The time of the run at a place of the ground.
  timeAt(y: number): number
}

export type Ground = {
  // The line on which the servers stand, and the place that is read when the page has just become the ground.
  line: number
  start: number
  // The road is so wide, and a phone has one lane.
  wide: number
  phone: boolean
  // How far a line that points away from the reader leans where it is read, for each pixel from the middle.
  lean: number
  // The dashes end in front of the servers.
  front: number
  // When the page has just become the ground: how far a fallen server reaches, the place that is half way from the servers to
  // another one on the screen, and the words of an element in their true size at a place.
  free: number
  half(y: number): number
  scale(el: HTMLElement, y: number): void
}

export const PX_PER_MS = 1.5
// The room for the heading before the first step, and between two steps.
const HEAD = 480
const GAP = 90
// The longest stretch without a word, in screens. A reader who sees more free road than that thinks that nothing comes any more.
const LONGEST = 0.6
// After the last step only the count runs on. So much of a screen of ground shows that, and then comes the end.
const AFTER = 1
// In the pause the count stands. That is what this page is about, so between its steps lies so much of a screen of free road,
// and the words in the pause have the half of it on both sides.
const QUIET = 0.5
// Items of one step lie apart by their times, but not farther than this.
const STAGGER = 120

const px = (n: number): string => `${Math.round(n * 10) / 10}px`

export function lay(run: Run, road: HTMLElement, marks: HTMLElement, stage: HTMLElement, ground: Ground): Way {
  const { line, start, wide, phone, lean, front } = ground
  const middle = stage.offsetWidth / 2
  const left = middle - wide / 2
  road.style.setProperty('--road', px(wide))
  road.style.setProperty('--left', px(left))

  const heading = road.querySelector<HTMLElement>('h2')!
  heading.style.top = px(start - 60 - heading.offsetHeight * long(heading))

  // The notes are not about this run. They lie in the free field before the heading, so nothing of the run moves for them.
  const aside = road.querySelector<HTMLElement>('.notes')
  const parts: Way['parts'] = []
  if (aside && aside.offsetHeight > 0) {
    const middle = ground.half(heading.offsetTop)
    ground.scale(aside, middle)
    const half = (aside.offsetHeight * long(aside)) / 2
    aside.style.top = px(middle - half)
    // It can be read as long as the servers stand, and is gone before the first one falls on it.
    parts.push({ el: aside, top: middle - half, end: middle + half, fades: ground.free + 6 })
  }

  // Letters that lie on the ground lean towards the point where all its lines meet. They are set against it, word by word
  // where they are large, so that they stand upright on the screen.
  const close = road.querySelector<HTMLElement>('.close')!
  for (const text of road.querySelectorAll<HTMLElement>('h2, h3, .silence p, .close p')) if (!text.querySelector('.w')) split(text)
  for (const el of road.querySelectorAll<HTMLElement>('.w, h3 .kind, .events > li, .close a')) {
    let x = el.offsetWidth / 2 - wide / 2
    // Up to the block that begins at the left edge of the road, and no farther: what lies above it changes when the page tips.
    for (let at: HTMLElement | null = el; at && !at.matches('.step, .silence, .close, h2'); at = at.offsetParent as HTMLElement | null) x += at.offsetLeft
    el.style.setProperty('--lean', `${((Math.atan(-x * lean * long(heading)) * 180) / Math.PI).toFixed(2)}deg`)
  }

  // Places and times that belong together, in the order of both.
  const knots: { t: number; y: number }[] = []
  // The road begins at the moment at which the stage stands before the press, so nobody is taken back by scrolling on.
  const early = span(run).from
  knots.push({ t: early, y: start })

  const pause = comeback(run)
  const quiet = (t: number): boolean => t >= run.samples[pause - 1]![0] && t < run.samples[pause]![0]

  const silence = road.querySelector<HTMLElement>('.silence')!
  let free = start + HEAD
  let before = early
  let ended = start
  const steps = [...road.querySelectorAll<HTMLElement>('.step')].map((el) => {
    const stretch = long(el)
    // The words of the pause lie before the step that ends it.
    const pausing = el.previousElementSibling === silence ? silence.offsetHeight * stretch : 0
    if (pausing) free = ended + QUIET * innerHeight + pausing
    const items = [...el.querySelectorAll<HTMLElement>('.events > li')]
    const times = items.map((item) => Number(item.dataset.t))
    const late = times.map((t) => (phone ? 0 : Math.min(STAGGER, (t - times[0]!) * PX_PER_MS)))
    items.forEach((item, i) => item.style.setProperty('--later', px(late[i]! / stretch)))
    const words = el.querySelector('h3')!
    const statement = words.offsetHeight * stretch
    const last = knots.at(-1)!
    const far = knots.length > 1 ? ended + LONGEST * innerHeight * (pausing ? 2 : 1) + pausing + statement : Infinity
    const rule = Math.max(free + (knots.length > 1 ? statement : 0), Math.min(far, last.y + (times[0]! - before) * PX_PER_MS))
    const top = rule - statement
    el.style.top = px(top)
    const end = top + el.offsetHeight * stretch
    if (pausing) {
      const begins = (ended + top - pausing) / 2
      silence.style.top = px(begins)
      parts.push({ el: silence, top: begins, end: begins + pausing })
    }
    ended = end
    // On a phone the items lie one after the other, so their places do not tell their times.
    times.forEach((t, i) => {
      const known = knots.at(-1)!
      if (t > known.t) knots.push({ t, y: Math.max(known.y + 0.5, rule + late[i]!) })
    })
    before = knots.at(-1)!.t
    free = end + (quiet(before) ? QUIET * innerHeight : GAP)
    for (const part of [words, ...items]) {
      const begins = top + part.offsetTop * stretch
      parts.push({ el: part, top: begins, end: begins + part.offsetHeight * stretch })
    }
    return { el, top, rule, last: knots.at(-1)!.y, end }
  })

  // The run ends with what it was about: how long the pause was.
  const done = Math.max(run.samples.at(-1)![0], run.events.at(-1)!.t_ms)
  const last = knots.at(-1)!
  const closing = close.offsetHeight * long(close)
  const end = Math.max(free + closing, Math.min(ended + LONGEST * innerHeight + closing, last.y + AFTER * innerHeight, last.y + (done - last.t) * PX_PER_MS))
  close.style.top = px(end - closing)
  parts.push({ el: close, top: end - closing, end })
  // The count has come to its end when the closing line is read, not at the last pixel under it.
  if (done > last.t) knots.push({ t: done, y: end - closing })

  const between = (from: 't' | 'y', to: 't' | 'y') => (n: number): number => {
    const i = Math.max(1, knots.findIndex((knot) => knot[from] >= n))
    const [a, b] = [knots[i - 1]!, knots[i] ?? knots[i - 1]!]
    if (n >= knots.at(-1)![from]) return knots.at(-1)![to]
    // Before the first knot the scale is the plain one.
    if (n <= knots[0]![from]) return knots[0]![to] + (n - knots[0]![from]) * (to === 'y' ? PX_PER_MS : 1 / PX_PER_MS)
    return a[to] + ((b[to] - a[to]) * (n - a[from])) / (b[from] - a[from])
  }
  const placeOf = between('t', 'y')

  // The answers of the caller, on both sides of each lane. A statement is written over the whole road.
  const gaps = run.samples.slice(1).map(([t], i) => t - run.samples[i]![0]).sort((a, b) => a - b)
  const usual = gaps[Math.floor(gaps.length / 2)]!
  const lanes = phone ? 1 : Math.max(1, stage.querySelectorAll('.server').length)
  const top = line + front
  // The outer dashes keep clear of the words.
  const out = phone ? 9 : 20
  let path = ''
  run.samples.forEach(([t], i) => {
    const y = placeOf(t)
    if (y < line) return
    const next = run.samples[i + 1]?.[0]
    // The last one is as long as the one before it. Those before the road begins do not reach into it: there the time stands almost still.
    const room = next === undefined ? y - placeOf(t - usual) : t <= early ? Math.min(next - t, usual) * PX_PER_MS : placeOf(Math.min(next, t + usual)) - y
    const dash = Math.max(2, room * 0.5)
    // On a phone the words need the whole width of the road.
    const covered = y + dash > end - closing - 12 || steps.some((step) => y + dash > step.top - 12 && y < (phone ? step.end : step.rule) + 4)
    for (let lane = 0; lane <= lanes; lane++)
      if (!covered || (!phone && (lane === 0 || lane === lanes))) path += `M${Math.round((wide * lane) / lanes + out + 4 + (lane === 0 ? -out : lane === lanes ? out : 0))} ${Math.round(y - top)}v${Math.round(dash)}`
  })
  marks.style.cssText = `left:${px(left - 4 - out)};top:${px(top)};width:${px(wide + 8 + 2 * out)};height:${px(start - top + 400)}`
  marks.innerHTML = `<svg class="answers" width="${Math.ceil(wide + 8 + 2 * out)}" height="${Math.ceil(end - top)}"><path d="${path}"/></svg>`

  return { steps, parts, end, timeAt: between('y', 't') }
}

// How much longer something is on the ground than in its own letters.
function long(el: HTMLElement): number {
  return new DOMMatrixReadOnly(getComputedStyle(el).transform).m22
}

// Puts each word of a text into an element of its own.
function split(el: HTMLElement): void {
  for (const node of [...el.childNodes]) {
    if (!(node instanceof Text)) continue
    node.replaceWith(...node.data.split(/(\s+)/).filter(Boolean).map((piece) => {
      if (!piece.trim()) return piece
      const word = document.createElement('span')
      word.className = 'w'
      word.textContent = piece
      return word
    }))
  }
}
