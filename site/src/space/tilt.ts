// The camera of the page. At the top the page is a flat screen. With the scroll it tips back over the line on which the servers
// stand, until it is the ground under them. The servers stay standing, at the far end, and the camera steps back to see
// them and the ground before them. Then the scroll drives the ground along under them.
// The scroll is the browser's own. This file only follows it, and finishes a move that was left half way.
import type { Run } from '../data/run.ts'
import type { Scene } from '../stage/stage.ts'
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

const rad = (degrees: number): number => (degrees * Math.PI) / 180

export function space(run: Run, scene: Scene): void {
  const root = document.documentElement
  const world = document.querySelector<HTMLElement>('.world')!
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
  sheet.before(marks)

  let way: Way
  let screen = 0
  let line = 0
  let tilt = 0
  let lag = 0
  // How far the camera looks down, at the top of the page and when the page is the ground.
  let looks: [number, number] = [0, 0]
  // How far it steps back while the page tips, and how far the picture moves up the screen.
  let back = 0
  let lift = 0
  // How far before the servers the ground lies that is read, a little over the lower edge of the screen.
  let eye = 0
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
  // The place of the scroll at which an event has just been read to its end.
  const place = (i: number): number => scrollFor(way.stops[i]! - line - eye)

  function measure(): void {
    root.classList.add('space')
    scene.measure()
    const css = getComputedStyle(root)
    const degrees = (name: string): number => parseFloat(css.getPropertyValue(name))
    screen = innerHeight
    line = room.offsetTop
    tilt = degrees('--tilt')
    looks = [degrees('--look'), 90 - tilt]
    lag = inMs(css.getPropertyValue('--time-lag'))
    const unit = parseFloat(css.getPropertyValue('--u'))
    const lens = parseFloat(getComputedStyle(world).perspective)
    const high = (name: string): number => stage.querySelector<HTMLElement>(name)!.offsetHeight

    // The scene goes into the upper part of the screen, from the feet of the servers to the top of the count.
    const phone = innerWidth <= 640
    const top = parseFloat(css.getPropertyValue('--band')) + (phone ? 14 : 24)
    const foot = screen * (phone ? 0.42 : 0.44)
    const tall = high('.server') + high('.beam') + high('.number')
    const [sin, cos] = [Math.sin(rad(looks[1])), Math.cos(rad(looks[1]))]
    const away = Math.max(lens / 0.86, (tall * cos * lens) / (foot - top) + tall * sin)
    back = away - lens
    lift = foot - line
    const below = screen - (phone ? 84 : 48) - foot
    eye = (below * away) / (lens * sin + below * cos)

    way = lay(run, road, marks, stage, { beam: stage.querySelector<HTMLElement>('.beam')!.offsetWidth, unit })
    const length = Math.max(scrollFor(way.stops.at(-1)! - line - eye), to())
    document.body.style.height = `${Math.ceil(length + screen)}px`
    shown = -1
    wake()
  }

  function draw(): void {
    const p = clamp((at - from()) / (to() - from()))
    const s = smooth(p)
    const angle = tilt * s
    const drive = gone(at)
    root.classList.toggle('tipped', p > 0)
    root.classList.toggle('away', p > 0.3)
    const move = `translate3d(0, ${(lift * s).toFixed(2)}px, ${(-back * s).toFixed(2)}px) rotateX(${angle.toFixed(3)}deg) translateY(${(-drive).toFixed(2)}px)`
    sheet.style.transform = p > 0 ? move : ''
    marks.style.transform = move
    world.style.perspectiveOrigin = p > 0 ? `50% ${(line + lift * s).toFixed(2)}px` : ''
    room.style.setProperty('--tip', `${angle.toFixed(3)}deg`)
    room.style.setProperty('--gone', `${drive.toFixed(2)}px`)
    scene.aim({ look: looks[0] + (looks[1] - looks[0]) * s, back: back * s, lift: lift * s, turn: yaw * (1 - s) })
    world.style.setProperty('--tipped', s.toFixed(3))
    world.style.setProperty('--flat', clamp(1 - p * 3.2).toFixed(3))
    world.style.setProperty('--late', clamp(s * 2.4 - 1.4).toFixed(3))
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
    const raise = since > 0 && since < 1 ? (from() + 0.17 * (to() - from())) * Math.sin(Math.PI * since) ** 2 : 0
    const goal = Math.max(window.scrollY, raise)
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
