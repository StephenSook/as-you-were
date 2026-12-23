// Lays the run on the ground in front of the servers. Down the road is later. Each server has a lane, and the rule over its
// item lies at its own time. The dashes beside the lanes are the answers that the caller got, one dash for each. In the
// pause there are none.
// The road has one scale: so many pixels for a millisecond. Where the items of a step need more room it gets longer, and a
// long time in which nothing happens but the count gets shorter.
import type { Run } from '../data/run.ts'

export type Way = {
  // For each step: where its statement begins, where its first and its last rule lie, and where its last word ends.
  steps: { el: HTMLElement; top: number; rule: number; last: number; end: number }[]
  // The statements and the items, each with its place.
  parts: { el: HTMLElement; top: number }[]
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
}

export const PX_PER_MS = 1.5
// The room for the heading before the first step, between two steps, and the longest stretch without a step.
const HEAD = 720
const GAP = 90
const LONGEST = 2400
const TAIL = 260
// Items of one step lie apart by their times, but not farther than this.
const STAGGER = 120

const px = (n: number): string => `${Math.round(n * 10) / 10}px`

export function lay(run: Run, road: HTMLElement, marks: HTMLElement, stage: HTMLElement, ground: Ground): Way {
  const { line, start, wide, phone } = ground
  const middle = stage.offsetWidth / 2
  const left = middle - wide / 2
  road.style.setProperty('--road', px(wide))
  road.style.setProperty('--left', px(left))

  const heading = road.querySelector<HTMLElement>('h2')!
  heading.style.top = px(start - 60 - heading.offsetHeight * long(heading))

  // Places and times that belong together, in the order of both.
  const knots: { t: number; y: number }[] = []
  const zero = run.events[0]!.t_ms
  const early = Math.max(run.samples[0]![0], zero - HEAD / PX_PER_MS)
  knots.push({ t: early, y: start })

  let free = start + HEAD
  let before = early
  const parts: Way['parts'] = []
  const steps = [...road.querySelectorAll<HTMLElement>('.step')].map((el) => {
    const stretch = long(el)
    const items = [...el.querySelectorAll<HTMLElement>('.events > li')]
    const times = items.map((item) => Number(item.dataset.t))
    const late = times.map((t) => (phone ? 0 : Math.min(STAGGER, (t - times[0]!) * PX_PER_MS)))
    items.forEach((item, i) => item.style.setProperty('--later', px(late[i]! / stretch)))
    const words = el.querySelector('h3')!
    const statement = words.offsetHeight * stretch
    const last = knots.at(-1)!
    const rule = Math.max(free + (knots.length > 1 ? statement : 0), Math.min(last.y + LONGEST, last.y + (times[0]! - before) * PX_PER_MS))
    const top = rule - statement
    el.style.top = px(top)
    const end = top + el.offsetHeight * stretch
    // On a phone the items lie one after the other, so their places do not tell their times.
    times.forEach((t, i) => {
      const known = knots.at(-1)!
      if (t > known.t) knots.push({ t, y: Math.max(known.y + 0.5, rule + late[i]!) })
    })
    before = knots.at(-1)!.t
    free = end + GAP
    for (const part of [words, ...items]) parts.push({ el: part, top: top + part.offsetTop * stretch })
    return { el, top, rule, last: knots.at(-1)!.y, end }
  })

  const done = Math.max(run.samples.at(-1)![0], run.events.at(-1)!.t_ms)
  const end = Math.max(steps.at(-1)!.end + TAIL, Math.min(knots.at(-1)!.y + LONGEST, knots.at(-1)!.y + (done - knots.at(-1)!.t) * PX_PER_MS))
  if (done > knots.at(-1)!.t) knots.push({ t: done, y: end })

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
  const top = line - 1800
  let path = ''
  run.samples.forEach(([t], i) => {
    const y = placeOf(t)
    if (y < top) return
    const next = Math.min(run.samples[i + 1]?.[0] ?? t + usual, t + usual)
    const dash = Math.max(2, (placeOf(next) - y) * 0.5 || usual * PX_PER_MS * 0.5)
    // On a phone the words need the whole width of the road.
    const covered = steps.some((step) => y + dash > step.top - 12 && y < (phone ? step.end : step.rule) + 4)
    for (let lane = 0; lane <= lanes; lane++)
      if (!covered || (!phone && (lane === 0 || lane === lanes))) path += `M${Math.round((wide * lane) / lanes + 4)} ${Math.round(y - top)}v${Math.round(dash)}`
  })
  marks.innerHTML = `<svg class="answers" width="${Math.ceil(wide + 8)}" height="${Math.ceil(end - top)}" style="left:${px(left - 4)};top:${px(top)}"><path d="${path}"/></svg>`

  return { steps, parts, end, timeAt: between('y', 't') }
}

// How much longer something is on the ground than in its own letters.
function long(el: HTMLElement): number {
  return new DOMMatrixReadOnly(getComputedStyle(el).transform).m22
}
