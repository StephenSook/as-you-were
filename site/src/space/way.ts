// Lays the run on the ground in front of the servers, to scale: so many pixels for each millisecond.
// Each server has a lane. Its lane is dark from its own panic to the moment its machines run again.
// The dashes between the lanes are the answers that the caller got, one dash for each. In the pause there are none.
import type { Run, RunEvent } from '../data/run.ts'

export type Way = {
  // Where on the sheet a moment of the run lies, in pixels from the top of the stage.
  top: number
  end: number
  // The place of each event of the list, in the list's order.
  stops: number[]
}

// All three are for a scene with a unit of 13 px, and grow with it.
const PX_PER_MS = 1.25
// Between the stage and the crash: room for the heading.
const HEAD = 330
const TAIL = 460

const px = (n: number): string => `${Math.round(n * 10) / 10}px`

export function lay(run: Run, road: HTMLElement, marks: HTMLElement, stage: HTMLElement, size: { beam: number; wide: number; unit: number }): Way {
  const { beam, wide, unit } = size
  const items = [...road.querySelectorAll<HTMLElement>('.events > li')]
  const lanes = [...stage.querySelectorAll<HTMLElement>('.server')]
  const height = stage.offsetHeight
  const middle = stage.offsetWidth / 2
  const pitch = beam / lanes.length
  const left = middle - (pitch * lanes.length) / 2
  marks.replaceChildren()
  const mark = (name: string, x: number, y: number, w: number, h: number): void => {
    const el = document.createElement('i')
    el.className = name
    el.style.cssText = `left:${px(x)};top:${px(y)};width:${px(w)};height:${px(h)}`
    marks.append(el)
  }

  // On a narrow screen a lane is too small for words. There the events lie one after the other over the whole road.
  if (matchMedia('(max-width: 640px)').matches) {
    let y = height + HEAD * 0.7
    const stops = items.map((item) => {
      const at = y
      item.style.cssText = `top:${px(at)}`
      y += item.offsetHeight * stretch(item)
      return at
    })
    for (const label of road.querySelectorAll<HTMLElement>('.ruler li')) {
      const first = items.findIndex((item) => item.dataset.t === label.dataset.t)
      label.style.top = px(stops[first]!)
    }
    return { top: -height * 4, end: y + TAIL / 2, stops }
  }

  const perMs = (PX_PER_MS * unit) / 13
  const zero = run.events.find((e) => e.step === 'panic')!.t_ms
  const at = (t: number): number => height + (HEAD * unit) / 13 + (t - zero) * perMs

  const stops = items.map((item, i) => {
    const e: RunEvent = run.events[i]!
    const lane = Math.max(0, e.server - 1)
    item.style.cssText = `left:${px(left + lane * pitch)};top:${px(at(e.t_ms))};width:${px(pitch)}`
    return at(e.t_ms)
  })
  for (const label of road.querySelectorAll<HTMLElement>('.ruler li')) label.style.top = px(at(Number(label.dataset.t)))

  lanes.forEach((_, lane) => {
    const own = run.events.filter((e) => e.server === lane + 1)
    const down = own.find((e) => e.step === 'panic')
    const up = own.find((e) => e.step === 'machine_runs')
    if (down && up) mark('hush', left + lane * pitch, at(down.t_ms), pitch, (up.t_ms - down.t_ms) * perMs)
  })

  const gaps = run.samples.slice(1).map(([t], i) => t - run.samples[i]![0]).sort((a, b) => a - b)
  const dash = Math.max(2, gaps[Math.floor(gaps.length / 2)]! * perMs * 0.5)
  const top = at(run.samples[0]![0])
  const end = at(Math.max(run.samples.at(-1)![0], run.events.at(-1)!.t_ms))
  const lines = lanes.map((_, lane) => lane * pitch).concat(lanes.length * pitch)
  const answers = document.createElementNS('http://www.w3.org/2000/svg', 'svg')
  answers.setAttribute('class', 'answers')
  answers.setAttribute('width', px(pitch * lanes.length + 8))
  answers.setAttribute('height', px(end - top + dash))
  answers.style.cssText = `left:${px(left - 4)};top:${px(top)}`
  const path = document.createElementNS('http://www.w3.org/2000/svg', 'path')
  path.setAttribute('d', lines.flatMap((x) => run.samples.map(([t]) => `M${Math.round(x + 4)} ${Math.round(at(t) - top)}v${Math.round(dash)}`)).join(''))
  answers.append(path)
  marks.append(answers)

  marks.style.setProperty('--every', px(100 * perMs))
  for (const x of [middle - wide / 2 - 26, middle + wide / 2 + 12]) mark('ticks', x, top, 14, end - top)
  road.style.setProperty('--shoulder', px(wide / 2))

  return { top, end: Math.max(...stops, end) + TAIL, stops }
}

// How much longer an item is on the ground than in its own letters.
function stretch(item: HTMLElement): number {
  return new DOMMatrixReadOnly(getComputedStyle(item).transform).m22
}
