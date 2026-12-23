// The camera of the page. At the top the page is a flat screen. With the scroll it tips back over the line on which the servers
// stand, until it is the ground under them. The servers stay standing. Then the scroll drives along the run.
// The scroll is the browser's own. This file only follows it, and finishes a move that was left half way.
import type { Run } from '../data/run.ts'
import { lay, type Way } from './way.ts'

const REST_MS = 110
const HINT_AFTER_MS = 900
const HINT_MS = 1300
// The part of the first screen of scroll that tips the page.
const FROM = 0.03
const TO = 0.52
// How much ground one pixel of scroll moves.
const SPEED = 1.5

const clamp = (n: number): number => Math.min(1, Math.max(0, n))
// The build writes 110ms as .11s.
const inMs = (time: string): number => parseFloat(time) * (/\dms/.test(time) ? 1 : 1000)
const smooth = (n: number): number => n * n * (3 - 2 * n)

export function space(run: Run): void {
  const root = document.documentElement
  const world = document.querySelector<HTMLElement>('.world')!
  const ground = document.querySelector<HTMLElement>('.ground')!
  const sheet = document.querySelector<HTMLElement>('[data-tilt]')!
  const stage = document.querySelector<HTMLElement>('.stage')!
  const room = stage.querySelector<HTMLElement>('.room')!
  const road = document.querySelector<HTMLElement>('.road')!
  const rail = road.querySelector<HTMLElement>('.rail')!
  const items = [...road.querySelectorAll<HTMLElement>('.events > li')]
  const links = [...rail.querySelectorAll<HTMLAnchorElement>('a')]
  const targets = links.map((link) => items.findIndex((item) => `#${item.id}` === link.hash))

  const marks = document.createElement('div')
  marks.className = 'marks'
  marks.setAttribute('aria-hidden', 'true')
  ground.after(marks)

  let way: Way
  let screen = 0
  let line = 0
  let tilt = 0
  let lag = 0
  // How far the camera steps back while the page tips.
  let back = 0
  let narrow = 1
  let shown = -1
  let at = window.scrollY
  let yaw = 0
  let look = 0
  let last = 0
  let frame = 0
  // The start of the hint, and 0 when there is none.
  let hint = 0

  const from = (): number => FROM * screen
  const to = (): number => TO * screen
  // The ground that has gone by at a place of the scroll. It starts softly, inside the tilt.
  const gone = (y: number): number => {
    const span = to() - from()
    const in1 = Math.min(Math.max(0, y - from()), span)
    return ((in1 * in1) / (2 * span) + Math.max(0, y - to())) * SPEED
  }
  const scrollFor = (ground: number): number => to() + Math.max(0, ground / SPEED - (to() - from()) / 2)
  // An event is read a little in front of the line of the servers.
  const place = (i: number): number => scrollFor(way.stops[i]! - line + 40)

  function measure(): void {
    root.classList.add('space')
    const css = getComputedStyle(root)
    screen = innerHeight
    line = room.offsetTop
    tilt = parseFloat(css.getPropertyValue('--tilt'))
    lag = inMs(css.getPropertyValue('--time-lag'))
    back = parseFloat(css.getPropertyValue('--back'))
    const unit = parseFloat(css.getPropertyValue('--u'))
    // The road is as wide as the beam and a shoulder on each side. A phone gives it the whole width.
    const beam = stage.querySelector<HTMLElement>('.beam')!.offsetWidth
    const wide = innerWidth <= 640 ? stage.offsetWidth : Math.min(stage.offsetWidth, beam * 1.09)
    narrow = wide / stage.offsetWidth
    way = lay(run, road, marks, stage, { beam, wide, unit })
    ground.style.top = `${way.top}px`
    ground.style.height = `${way.end - way.top}px`
    ground.style.setProperty('--stage-end', `${stage.offsetHeight - way.top}px`)
    ground.style.setProperty('--line', `${line - way.top}px`)
    const length = Math.max(scrollFor(way.stops.at(-1)! - line + 40), to())
    document.body.style.height = `${Math.ceil(length + screen)}px`
    shown = -1
    wake()
  }

  function draw(): void {
    const p = clamp((at - from()) / (to() - from()))
    const s = smooth(p)
    const move = `translateZ(${(-back * s).toFixed(2)}px) rotateX(${(tilt * s).toFixed(3)}deg) translateY(${(-gone(at)).toFixed(2)}px)`
    root.classList.toggle('tipped', p > 0)
    root.classList.toggle('away', p > 0.3)
    sheet.style.transform = p > 0 ? move : ''
    marks.style.transform = move
    ground.style.transform = p > 0 ? `${move} scaleX(${(1 - (1 - narrow) * s).toFixed(4)})` : ''
    room.style.setProperty('--tip', `${(tilt * s).toFixed(3)}deg`)
    room.style.setProperty('--yaw', `${(yaw * (1 - s)).toFixed(3)}deg`)
    world.style.setProperty('--tipped', s.toFixed(3))
    world.style.setProperty('--flat', clamp(1 - p * 3.2).toFixed(3))
    // The count turns white when the night is behind it. A phone's road is no wider than the count, so there it is sooner.
    world.style.setProperty('--night', clamp((s - (narrow < 1 ? 0.5 : 0.12)) * 3).toFixed(3))
    world.style.setProperty('--late', clamp(s * 2.4 - 1.4).toFixed(3))
    world.style.setProperty('--away', clamp((gone(at) - gone(to())) / 260).toFixed(3))
    const reading = targets.findLastIndex((i) => i >= 0 && at >= place(i) - 60)
    if (reading !== shown) {
      links.forEach((link, i) => (i === reading ? link.setAttribute('aria-current', 'step') : link.removeAttribute('aria-current')))
      shown = reading
    }
  }

  function tick(now: number): void {
    // The clock of a frame can lie a little before the moment that asked for it.
    const dt = Math.min(64, Math.max(0, now - last))
    last = now
    // After the run the page lifts once, a little, to show that there is a road under it.
    const since = hint ? (now - hint) / HINT_MS : 1
    if (since >= 1) hint = 0
    const lift = since > 0 && since < 1 ? (from() + 0.17 * (to() - from())) * Math.sin(Math.PI * since) ** 2 : 0
    const goal = Math.max(window.scrollY, lift)
    const step = 1 - Math.exp(-dt / lag)
    at += (goal - at) * step
    if (Math.abs(goal - at) < 0.3) at = goal
    yaw += (look - yaw) * (1 - Math.exp(-dt / 220))
    if (Math.abs(look - yaw) < 0.004) yaw = look
    draw()
    frame = hint || at !== goal || yaw !== look ? requestAnimationFrame(tick) : 0
  }
  function wake(): void {
    if (frame) return
    last = performance.now()
    frame = requestAnimationFrame(tick)
  }

  // A drive to a place of the scroll. A hand on the wheel, the screen or a key ends it.
  let drive = 0
  const halt = (): void => {
    cancelAnimationFrame(drive)
    drive = 0
  }
  function go(y: number, ms: number): void {
    halt()
    const start = window.scrollY
    const zero = performance.now()
    const step = (now: number): void => {
      const t = clamp((now - zero) / ms)
      window.scrollTo(0, start + (y - start) * (1 - (1 - t) ** 3))
      drive = t < 1 ? requestAnimationFrame(step) : 0
    }
    drive = requestAnimationFrame(step)
  }

  // Never left half way: after a rest the page finishes the move, or lies back when it had hardly begun.
  let touched = false
  let rest = 0
  let before = window.scrollY
  let down = true
  const settle = (): void => {
    const y = window.scrollY
    if (touched || drive || y <= 0 || y >= to()) return
    const p = clamp((y - from()) / (to() - from()))
    go(p > (down ? 0.12 : 0.88) ? Math.ceil(to()) : 0, 520)
  }
  const wait = (): void => {
    clearTimeout(rest)
    rest = window.setTimeout(settle, REST_MS)
  }
  addEventListener('scroll', () => {
    const y = window.scrollY
    if (y !== before) down = y > before
    before = y
    hint = 0
    wake()
    wait()
  }, { passive: true })
  addEventListener('wheel', halt, { passive: true })
  addEventListener('keydown', halt)
  addEventListener('touchstart', () => ((touched = true), halt()), { passive: true })
  for (const name of ['touchend', 'touchcancel'] as const) addEventListener(name, () => ((touched = false), wait()), { passive: true })

  // A link of the rail, a link in the address, or the focus of the keyboard: drive to the event.
  const target = (hash: string): number => items.findIndex((item) => `#${item.id}` === hash)
  rail.addEventListener('click', (click) => {
    const link = (click.target as Element).closest('a')
    const i = link ? target(link.hash) : -1
    if (i < 0) return
    click.preventDefault()
    history.replaceState(null, '', link!.hash)
    go(place(i), 900)
  })
  road.addEventListener('focusin', (focus) => {
    const i = items.findIndex((item) => item.contains(focus.target as Node))
    if (i >= 0) go(place(i), 500)
  })
  stage.addEventListener('focusin', () => {
    if (window.scrollY > 0) go(0, 500)
  })

  // The room turns a little with the pointer. From the press to the end of the run the camera is still.
  if (matchMedia('(hover: hover) and (pointer: fine)').matches) {
    addEventListener('pointermove', (move) => {
      if (stage.dataset.pressed !== undefined && stage.dataset.played === undefined) return
      look = (0.5 - move.clientX / innerWidth) * 7
      wake()
    }, { passive: true })
    stage.querySelector('.crash')!.addEventListener('click', () => {
      look = yaw
    })
  }

  stage.addEventListener('played', () => {
    hint = performance.now() + HINT_AFTER_MS
    wake()
  })

  world.append(rail)
  measure()
  if (location.hash.length > 1) {
    const i = target(location.hash)
    if (i >= 0) window.scrollTo(0, place(i))
  }
  let width = innerWidth
  let height = innerHeight
  addEventListener('resize', () => {
    // The bar of a phone's browser comes and goes: that alone is no new screen.
    if (innerWidth === width && Math.abs(innerHeight - height) < 120) return
    width = innerWidth
    height = innerHeight
    measure()
  })
}

// True when the page may move: someone wants motion, and the screen is high enough for the first screen.
export const roomy = (): boolean => !matchMedia('(prefers-reduced-motion: reduce)').matches && innerHeight >= 560
