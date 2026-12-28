// The camera of the page. At the top the page is a flat screen. With the scroll it tips back over the line on which the servers
// stand, until it is the ground under them. The servers stay standing, at the far end, and the camera steps back to see
// them and the ground before them. Then the scroll drives the ground along under them.
// The scroll is the browser's own. This file only follows it, and finishes a move that was left half way.
import type { Run } from '../data/run.ts'
import { span } from '../stage/render.ts'
import type { Scene } from '../stage/stage.ts'
import { lay, type Way } from './way.ts'

const REST_MS = 110
// When the hand rests, the moves that have begun go on to their end by themselves. None takes longer than this.
const MOVES_MS = 1500
// The part of the tilt in which the scene gives up its own time and takes the time of the road.
const HANDS = [0.25, 0.85] as const
const HINT_AFTER_MS = 900
const HINT_MS = 1300
// The part of the first screen of scroll that tips the page.
const FROM = 0.03
const TO = 0.52
// A phone, or a tablet that is held upright: the style sheets ask the same.
const UPRIGHT = '(max-width: 640px), (max-width: 900px) and (orientation: portrait)'
// Three lanes of this width together hold the lines of the logs in few rows.
const ROW = 720
// The road is as wide as three servers stand, also when there is one. In units of the scene.
const LANES = 64.8
// How much ground one pixel of scroll moves.
const SPEED = 1.5

const clamp = (n: number): number => Math.min(1, Math.max(0, n))
// The build writes 110ms as .11s.
const inMs = (time: string): number => parseFloat(time) * (/\dms/.test(time) ? 1 : 1000)
const smooth = (n: number): number => n * n * (3 - 2 * n)

const rad = (degrees: number): number => (degrees * Math.PI) / 180

// True when the page may move: someone wants motion, and the screen is high enough for the first screen.
const roomy = (): boolean => !matchMedia('(prefers-reduced-motion: reduce)').matches && innerHeight >= 560

// The parts of the road that a reader can be at.
const parts = '.road h2, .road .step, .road .close'

// Takes the page into space while the screen has room for it. A reader who zooms in, or turns the phone, has a low screen all of
// a sudden. There the page lies flat and scrolls as any other, as when it is opened so.
export function space(run: Run, scene: Scene): void {
  let up = roomy() ? rise(run, scene) : undefined
  // Which part of the flat road is read. When the resize is heard, everything lies elsewhere already.
  let read = -1
  addEventListener('scroll', () => {
    if (up) return
    const all = [...document.querySelectorAll(parts)]
    // The last part ends with the page, so it may never come up that far.
    const done = window.scrollY + innerHeight > document.documentElement.scrollHeight - 2
    read = done ? all.length - 1 : all.findLastIndex((el) => el.getBoundingClientRect().top < innerHeight / 4)
  }, { passive: true })
  let width = innerWidth
  let height = innerHeight
  addEventListener('resize', () => {
    // The bar of a phone's browser comes and goes: that alone is no new screen.
    if (innerWidth === width && Math.abs(innerHeight - height) < 120) return
    width = innerWidth
    height = innerHeight
    if (up && roomy()) return up.measure()
    if (!up && roomy()) return void (up = rise(run, scene, read))
    up?.leave()
    up = undefined
    scene.measure()
    scene.aim({ back: 0, lift: 0, turn: 0 })
  })
}

// `read`: the reader comes from the flat page, and stays at the part of the road that is read there. -1 is above the road.
function rise(run: Run, scene: Scene, read?: number): { measure(): void; leave(): void } {
  const root = document.documentElement
  const world = document.querySelector<HTMLElement>('.world')!
  const sheet = document.querySelector<HTMLElement>('[data-tilt]')!
  const stage = document.querySelector<HTMLElement>('.stage')!
  const room = stage.querySelector<HTMLElement>('.room')!
  const road = document.querySelector<HTMLElement>('.road')!
  // The road as it lies on the flat page. On the ground each part of it gets a place of its own.
  const flat = road.cloneNode(true) as HTMLElement
  const over = new AbortController()
  const { signal } = over
  const { from: standing } = span(run)
  const rail = road.querySelector<HTMLElement>('.rail')!
  const heading = road.querySelector<HTMLElement>('h2')!
  const steps = [...road.querySelectorAll<HTMLElement>('.step')]
  const links = [...rail.querySelectorAll<HTMLAnchorElement>('a')]
  // The step that an address with a # leads to, and -1 for none.
  const target = (hash: string): number => steps.findIndex((step) => hash.length > 1 && step.querySelector(`[id="${CSS.escape(hash.slice(1))}"]`))

  const marks = document.createElement('div')
  marks.className = 'marks'
  marks.setAttribute('aria-hidden', 'true')
  sheet.before(marks)

  let way: Way
  let screen = 0
  // How much of the stage lies under the lower edge of a low screen. The first scroll brings it up, and only then the page tips.
  let hidden = 0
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
  // How far before the servers the ground is free: a fallen server reaches to here.
  let free = 0
  let shown = -2
  // The time of the run that is shown, and how far the moves that have begun are ahead of it.
  let clock = 0
  let ahead = 0
  let moved = 0
  let at = window.scrollY
  let yaw = 0
  let look = 0
  let last = 0
  let frame = 0
  // The start of the hint, and 0 when there is none.
  let hint = 0

  const from = (): number => hidden + FROM * screen
  const to = (): number => hidden + TO * screen
  // The ground that has gone by at a place of the scroll. It starts softly, inside the tilt.
  const gone = (y: number): number => {
    const span = to() - from()
    const in1 = Math.min(Math.max(0, y - from()), span)
    return ((in1 * in1) / (2 * span) + Math.max(0, y - to())) * SPEED
  }
  const scrollFor = (ground: number): number => to() + Math.max(0, ground / SPEED - (to() - from()) / 2)
  // The place of the scroll at which a step can be read: from its statement, if it is long, or to its end.
  const place = (i: number): number => {
    const { top, last, end } = way.steps[i]!
    return scrollFor(Math.max(last + 4 - eye, Math.min(end + 36 - eye, top - free - 6)) - line)
  }

  function measure(): void {
    root.classList.add('space')
    scene.measure()
    const css = getComputedStyle(root)
    const degrees = (name: string): number => parseFloat(css.getPropertyValue(name))
    screen = innerHeight
    hidden = Math.max(0, stage.offsetHeight - screen)
    world.style.setProperty('--hidden', `${hidden}px`)
    line = room.offsetTop
    tilt = degrees('--tilt')
    looks = [degrees('--look'), 90 - tilt]
    lag = inMs(css.getPropertyValue('--time-lag'))
    const unit = parseFloat(css.getPropertyValue('--u'))
    const lens = parseFloat(getComputedStyle(world).perspective)
    const high = (name: string): number => stage.querySelector<HTMLElement>(name)!.offsetHeight

    // The scene goes into the upper part of the screen, from the feet of the servers to the top of the count.
    const phone = matchMedia(UPRIGHT).matches
    const top = parseFloat(css.getPropertyValue('--band')) + (phone ? 14 : 24)
    const foot = screen * (phone ? 0.33 : 0.44)
    const tall = high('.server') + high('.beam') + high('.number')
    const [sin, cos] = [Math.sin(rad(looks[1])), Math.cos(rad(looks[1]))]
    const away = Math.max(lens / 0.86, (tall * cos * lens) / (foot - top) + tall * sin)
    back = away - lens
    lift = foot - line
    const below = screen - (phone ? 86 : 40) - foot
    // How large a thing on the ground is on the screen, how far below the feet of the servers it is there, and the way back.
    const near = (y: number): number => lens / (away - y * cos)
    const seen = (y: number): number => y * sin * near(y)
    const lies = (low: number): number => (low * away) / (lens * sin + low * cos)
    const scale = (el: HTMLElement, y: number): void => {
      el.style.setProperty('--far', (1 / near(y)).toFixed(4))
      el.style.setProperty('--long', (lens / (near(y) * away * sin)).toFixed(4))
    }
    eye = lies(below)
    free = high('.first') * 1.12 + (phone ? 96 : 116)

    // The words of the road are given in the size that they have on the screen, a little before the place that is read.
    const reads = eye * (phone ? 0.6 : 0.66)
    scale(road, reads)
    const beam = stage.querySelector<HTMLElement>('.beam')!.offsetWidth
    const wide = phone ? ((innerWidth - 28) * (away - eye * cos)) / lens : Math.max(beam, LANES * unit, ROW / near(reads))
    const lean = cos / (away - eye * 0.5 * cos)
    const front = high('.first .top') * 0.9
    const feet = line + gone(to())
    // Half way down the screen from the feet of the servers to a place on the ground.
    const half = (y: number): number => feet + lies(seen(y - feet) / 2)
    way = lay(run, road, marks, stage, { line, start: feet + eye, wide, phone, lean, front, free: feet + free, half, scale: (el, y) => scale(el, y - feet) })
    const length = Math.max(scrollFor(way.end - line - eye), to())
    document.body.style.height = `${Math.ceil(length + screen)}px`
    shown = -2
    wake()
  }

  // Scrolling is time. The scene shows the run at the time that lies under the reader's eye: what has gone by has happened.
  function tell(p: number, drive: number, now: number, dt: number): void {
    const share = smooth(clamp((p - HANDS[0]) / (HANDS[1] - HANDS[0])))
    if (share === 0) {
      ahead = 0
      clock = scene.own()
      return scene.scrub(null)
    }
    const own = scene.own()
    // Never to a moment before the one at which the stage stood when the button was there to be pressed.
    const t = own + (Math.max(standing, way.timeAt(line + drive + eye)) - own) * share
    const step = t - clock
    clock = t
    if (step !== 0) {
      moved = now
      // Forwards the time catches up with the moves. Backwards they go back too, and are gone before their event is.
      ahead = Math.max(0, ahead - Math.abs(step)) * (step < 0 ? Math.exp(-dt / 90) : 1)
    } else if (share === 1 && now - moved > REST_MS) ahead = Math.min(MOVES_MS, ahead + dt)
    scene.scrub(t, ahead)
  }

  function draw(now: number, dt: number): void {
    const p = clamp((at - from()) / (to() - from()))
    const s = smooth(p)
    const angle = tilt * s
    const drive = gone(at)
    root.classList.toggle('tipped', p > 0)
    root.classList.toggle('away', p > 0.3)
    // Who scrolls away while the run plays has seen enough of it.
    if (p > HANDS[0]) scene.finish()
    tell(p, drive, now, dt)
    const move = `translate3d(0, ${(lift * s).toFixed(2)}px, ${(-back * s).toFixed(2)}px) rotateX(${angle.toFixed(3)}deg) translateY(${(-drive).toFixed(2)}px)`
    sheet.style.transform = p > 0 ? move : ''
    // The dashes go by behind a window that ends at the servers.
    marks.style.transform = `translate3d(0, ${(lift * s).toFixed(2)}px, ${(-back * s).toFixed(2)}px) rotateX(${angle.toFixed(3)}deg)`
    ;(marks.firstElementChild as SVGElement).style.transform = `translateY(${(-drive).toFixed(2)}px)`
    world.style.translate = hidden ? `0 ${(-Math.min(at, hidden) * (1 - s)).toFixed(2)}px` : ''
    world.style.perspectiveOrigin = p > 0 ? `50% ${(line + lift * s).toFixed(2)}px` : ''
    room.style.setProperty('--tip', `${angle.toFixed(3)}deg`)
    room.style.setProperty('--gone', `${drive.toFixed(2)}px`)
    scene.aim({ look: looks[0] + (looks[1] - looks[0]) * s, back: back * s, lift: lift * s, turn: yaw * (1 - s) })
    world.style.setProperty('--tipped', s.toFixed(3))
    world.style.setProperty('--flat', clamp(1 - p * 3.2).toFixed(3))
    world.style.setProperty('--late', clamp(s * 2.4 - 1.4).toFixed(3))
    // The step whose first rule has come up to the place that is read.
    const read = line + drive + eye
    const reading = p < 1 ? -1 : way.steps.findLastIndex((step) => read >= step.rule)
    // What comes to the servers makes room for them.
    const clear = (top: number): string => clamp((top - line - drive - free) / 90 + 1).toFixed(3)
    heading.style.opacity = clear(heading.offsetTop)
    for (const { el, top, fades } of way.parts) el.style.opacity = clear(fades ?? top)
    if (reading !== shown) {
      steps.forEach((el, i) => el.toggleAttribute('data-now', i === reading))
      const here = steps[reading]
      links.forEach((link) => (here && target(link.hash) === reading ? link.setAttribute('aria-current', 'step') : link.removeAttribute('aria-current')))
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
    stage.style.setProperty('--nudge', since > 0 && since < 1 ? Math.sin(Math.PI * since).toFixed(3) : '0')
    const step = 1 - Math.exp(-dt / lag)
    at += (goal - at) * step
    if (Math.abs(goal - at) < 0.3) at = goal
    yaw += (look - yaw) * (1 - Math.exp(-dt / 220))
    if (Math.abs(look - yaw) < 0.004) yaw = look
    draw(now, dt)
    const resting = at >= to() && ahead < MOVES_MS
    frame = hint || at !== goal || yaw !== look || resting ? requestAnimationFrame(tick) : 0
  }
  function wake(): void {
    if (frame) return
    last = performance.now()
    frame = requestAnimationFrame(tick)
  }

  // A drive to a place of the scroll. A hand on the wheel, the screen or a key ends it, and so does each scroll that is not its own:
  // no event tells of a hand on the scroll bar.
  let drive = 0
  const halt = (): void => {
    cancelAnimationFrame(drive)
    drive = 0
  }
  function go(y: number, ms: number): void {
    halt()
    const start = window.scrollY
    const zero = performance.now()
    // Where the last step left the page. Before the first one the browser itself may bring the link of the keyboard into view.
    let left: number | undefined
    const step = (now: number): void => {
      if (left !== undefined && Math.abs(window.scrollY - left) > 1) return halt()
      const t = clamp((now - zero) / ms)
      window.scrollTo(0, start + (y - start) * (1 - (1 - t) ** 3))
      left = window.scrollY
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
    if (touched || drive || y <= hidden || y >= to()) return
    const p = clamp((y - from()) / (to() - from()))
    go(p > (down ? 0.12 : 0.88) ? Math.ceil(to()) : down ? hidden : 0, 520)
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
  }, { passive: true, signal })
  addEventListener('wheel', halt, { passive: true, signal })
  addEventListener('keydown', halt, { signal })
  addEventListener('touchstart', () => ((touched = true), halt()), { passive: true, signal })
  for (const name of ['touchend', 'touchcancel'] as const) addEventListener(name, () => ((touched = false), wait()), { passive: true, signal })

  stage.querySelector('.down')!.addEventListener('click', (click) => {
    click.preventDefault()
    go(Math.ceil(to()), 900)
  }, { signal })
  // A link of the rail, a link in the address, or the focus of the keyboard: drive to the step.
  rail.addEventListener('click', (click) => {
    const link = (click.target as Element).closest('a')
    const i = link ? target(link.hash) : -1
    if (i < 0) return
    click.preventDefault()
    history.replaceState(null, '', link!.hash)
    go(place(i), 900)
  })
  // A pointer focuses too when it is pressed, and must not lose the link that it is on.
  const byKey = (focus: FocusEvent): boolean => (focus.target as Element).matches(':focus-visible')
  road.addEventListener('focusin', (focus) => {
    if (!byKey(focus)) return
    const link = focus.target as HTMLElement
    const part = way.parts.find(({ el }) => el.contains(link))
    if (!part) return
    const { el, top, end } = part
    // The step is driven to its place, and farther when the link lies below what can be seen there. A row is as high as the
    // highest one beside it, so it is the link that counts. And not so far that the row fades before the servers.
    const i = steps.findIndex((step) => step.contains(link))
    const foot = top + ((link.offsetTop + link.offsetHeight) * (end - top)) / el.offsetHeight
    const seen = scrollFor(foot + 36 - eye - line)
    go(i < 0 ? seen : Math.min(Math.max(place(i), seen), scrollFor(top - free - 6 - line)), 500)
  })
  stage.addEventListener('focusin', (focus) => {
    const y = (focus.target as Element).closest('.label, .other, .down') ? hidden : 0
    if (byKey(focus) && window.scrollY !== y) go(y, 500)
  }, { signal })

  // The room turns a little with the pointer. From the press to the end of the run the camera is still.
  if (matchMedia('(hover: hover) and (pointer: fine)').matches) {
    addEventListener('pointermove', (move) => {
      if (stage.dataset.pressed !== undefined && stage.dataset.played === undefined) return
      look = (0.5 - move.clientX / innerWidth) * 7
      wake()
    }, { passive: true, signal })
    for (const button of stage.querySelectorAll('.crash, .again')) button.addEventListener('click', () => (look = yaw), { signal })
  }

  // Not under the hand that holds the slider, and not while the crash is played again.
  stage.addEventListener('input', () => (hint = 0), { signal })
  stage.querySelector('.again')!.addEventListener('click', () => (hint = 0), { signal })
  stage.addEventListener('played', () => {
    hint = performance.now() + HINT_AFTER_MS
    wake()
  }, { signal })

  const reading = read === undefined ? undefined : document.querySelectorAll<HTMLElement>(parts)[read]
  world.append(rail)
  measure()
  if (reading) {
    const i = steps.indexOf(reading)
    window.scrollTo(0, i >= 0 ? place(i) : reading.matches('.close') ? document.documentElement.scrollHeight : Math.ceil(to()))
  }
  // A link to an event opens at that event, but only once: the reader may have gone on since.
  let opened = -1
  const open = (): void => {
    const linked = target(location.hash)
    if (linked < 0) return
    window.scrollTo(0, place(linked))
    opened = window.scrollY
  }
  if (read === undefined) open()
  // The letters can come after the page. Every length on the road follows from them. WebKit sends no "loadingdone", and a
  // letter that is asked for later is not in this "ready", so both are heard.
  const lettered = (): void => {
    if (signal.aborted) return
    const waiting = window.scrollY === opened
    measure()
    if (waiting) open()
  }
  void document.fonts.ready.then(lettered)
  document.fonts.addEventListener('loadingdone', lettered, { signal })

  // Takes back all that was set here. The reader stays at what was read, and the focus where it was.
  function leave(): void {
    over.abort()
    halt()
    cancelAnimationFrame(frame)
    clearTimeout(rest)
    const here = at < to() ? -1 : [...document.querySelectorAll<HTMLElement>(parts)].findLastIndex((el) => parseFloat(el.style.top) <= line + gone(at) + eye)
    const focus = [...links, ...road.querySelectorAll('a')].indexOf(document.activeElement as HTMLAnchorElement)
    marks.remove()
    rail.remove()
    road.replaceWith(flat)
    root.classList.remove('space', 'tipped', 'away')
    for (const [el, ...set] of [
      [document.body, 'height'], [sheet, 'transform'], [world, 'translate', 'perspective-origin', '--hidden', '--tipped', '--flat', '--late'],
      [stage, '--nudge'], [room, '--tip', '--gone'],
    ] as [HTMLElement, ...string[]][]) for (const name of set) el.style.removeProperty(name)
    scene.scrub(null)
    if (focus >= 0) flat.querySelectorAll('a')[focus]!.focus({ preventScroll: true })
    if (here >= 0) document.querySelectorAll(parts)[here]!.scrollIntoView()
    else window.scrollTo(0, 0)
  }
  return { measure, leave }
}
