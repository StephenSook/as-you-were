// The stage that the build wrote, brought to life. It has one way to change: it is given a moment of the run and shows
// the state of that moment. By itself it plays the run in real time. The scroll can take the time into its own hand.
import type { Run } from '../data/run.ts'
import { type Camera, sheet } from './light.ts'
import { onBeam } from './recovery.ts'
import { came, labelHtml, says, shown, span, waits, whose, wordAt } from './render.ts'
import { type ServerNow, type State, stateAt } from './state.ts'
import { onTape } from './tape.ts'

export type Scene = {
  // The time that the stage has come to by itself.
  own(): number
  // The caller opens the stage, so that nothing counts behind the entrance.
  start(): void
  // Shows another moment than its own. null gives the stage its own time back.
  scrub(t: number | null, ahead?: number): void
  // Ends the run that plays, as if it had been watched to its end.
  finish(): void
  // Stops the run at a moment.
  seek(t: number): void
  aim(camera: Partial<Camera>): void
  // The light alone, for the entrance.
  light(amount: number): void
  measure(): void
}

// The moves of the last event may end after the last answer of the run.
const TAIL_MS = 600
// Before the crash is played once more every server stands again for so long.
const AGAIN_MS = 600
// When the hand stops the run, the moves that have begun go on to their end. None takes longer than this.
const MOVES_MS = 1500

export function mount(stage: HTMLElement, run: Run, repo: string): Scene {
  const world = stage.closest<HTMLElement>('.world')!
  const room = stage.querySelector<HTMLElement>('.room')!
  const count = stage.querySelector<HTMLElement>('.count')!
  const copies = stage.querySelectorAll<HTMLElement>('.deep')
  const servers = [...stage.querySelectorAll<HTMLElement>('.server')]
  const button = stage.querySelector<HTMLButtonElement>('.crash')!
  const press = button.querySelector<HTMLElement>('.press')!
  const said = stage.querySelector<HTMLElement>('.said')!
  const recovery = run.recovery && onBeam(stage, run.recovery, run.pause_ms)
  const label = stage.querySelector<HTMLElement>('.label')!
  const { lead, from, to, told, after: next } = span(run)
  const still = matchMedia('(prefers-reduced-motion: reduce)').matches

  const floor = sheet(world)
  const camera: Camera = { look: parseFloat(getComputedStyle(world).getPropertyValue('--look')), back: 0, lift: 0, turn: 0, near: 0 }
  let lit = 1
  let last: State | undefined
  // Whether the button says that the answer came. It says so only after the press.
  let answered: boolean | undefined

  // The words change their colour when the edge of the light goes by behind them.
  const relight = (): void => {
    world.dataset.ground = floor.paint(lit, camera) ? 'running' : 'silent'
  }
  const light = (amount: number): void => {
    lit = amount
    world.style.setProperty('--lit', amount.toFixed(3))
    relight()
  }

  const parts = { fall: '--fall', up: '--up', gone: '--gone', next: '--next' } as const
  const dress = (el: HTMLElement, n: number, now: ServerNow, was: ServerNow | undefined): void => {
    for (const [name, property] of Object.entries(parts) as [keyof typeof parts, string][])
      if (now[name] !== was?.[name]) el.style.setProperty(property, String(Math.round(now[name] * 1e4) / 1e4))
    if (now.state !== was?.state) el.dataset.state = now.state
    if (now.panic !== was?.panic) el.querySelector('.panic')!.textContent = now.panic
    if (now.said !== was?.said) el.querySelector('.does')!.textContent = wordAt(run, now.said, n).replace('. ', '.\n')
    el.toggleAttribute('data-hit', now.hit)
    el.toggleAttribute('data-full', now.full)
    el.toggleAttribute('data-protected', now.protected)
  }

  function paint(t: number, ahead: number): void {
    const now = stateAt(run, t, still ? Infinity : ahead)
    if (now.count !== last?.count) {
      const text = shown(now.count)
      count.textContent = text
      for (const copy of copies) copy.dataset.n = text
    }
    if ('pressed' in stage.dataset && (now.count >= next) !== answered) {
      answered = now.count >= next
      press.textContent = answered ? came(run) : waits(run)
    }
    if (now.light !== last?.light) light(now.light)
    if (now.recovery !== last?.recovery || now.silent !== last?.silent) recovery?.(now.recovery, now.silent)
    servers.forEach((el, i) => dress(el, i + 1, now.servers[i]!, last?.servers[i]))
    tape.show(t)
    last = now
  }

  // The stage's own time, and the hand that may hold another one.
  let time = lead
  let after = 0
  let held = false
  const show = (): void => {
    if (!held) paint(time, after)
  }

  let frame = 0
  function play(start: number, end: number, tail: number, done?: () => void): void {
    cancelAnimationFrame(frame)
    const zero = performance.now()
    const tick = (): void => {
      const now = start + Math.max(0, performance.now() - zero)
      const before = time
      time = Math.min(now, end)
      after = now - time
      show()
      if (time >= told) tell()
      const news = run.events.findLast((e) => e.t_ms > before && e.t_ms <= time)
      if (news) said.textContent = `${news.server > 0 ? `Server ${news.server}: ` : ''}${news.step === 'panic' ? wordAt(run, news.step, news.server) : says(run, news)}`
      if (now < end + tail) frame = requestAnimationFrame(tick)
      else done?.()
    }
    frame = requestAnimationFrame(tick)
  }

  // The result takes the place of the button, and the line at the foot says what the button said.
  const tell = (): void => {
    if ('told' in stage.dataset) return
    stage.dataset.told = ''
    label.innerHTML = labelHtml(run, repo, whose(run))
  }
  const ended = (): void => {
    cancelAnimationFrame(frame)
    time = to
    after = Infinity
    show()
    stage.dataset.played = ''
    delete stage.dataset.moved
    tell()
  }
  const played = (): void => {
    ended()
    stage.dispatchEvent(new Event('played'))
  }

  // From the crash, from a little before it, or from the moment at which the hand has stopped it.
  function playOn(start: number): void {
    stage.dataset.pressed = ''
    for (const over of ['moved', 'played', 'told']) delete stage.dataset[over]
    label.innerHTML = labelHtml(run, repo)
    button.setAttribute('aria-disabled', 'true')
    answered = undefined
    time = start
    after = 0
    show()
    play(start, to, Math.max(0, run.events.at(-1)!.t_ms + TAIL_MS - to), played)
  }

  function seek(t: number): void {
    cancelAnimationFrame(frame)
    stage.dataset.pressed = stage.dataset.played = ''
    if (t >= to) return ended()
    delete stage.dataset.told
    stage.dataset.moved = ''
    // The hand takes the moves along, forwards and backwards.
    const begun = Math.max(0, Math.min(MOVES_MS, after) - Math.abs(t - time))
    time = Math.max(lead, t)
    after = begun
    show()
    tape.tell(time)
    const zero = performance.now()
    const settle = (): void => {
      after = Math.min(MOVES_MS, begun + Math.max(0, performance.now() - zero))
      show()
      if (after < MOVES_MS) frame = requestAnimationFrame(settle)
    }
    frame = requestAnimationFrame(settle)
  }

  const tape = onTape(stage, run, repo, {
    to: seek,
    on: () => playOn(time),
  })

  button.addEventListener('click', () => {
    if (!('pressed' in stage.dataset)) playOn(from)
  })
  stage.querySelector('.again')!.addEventListener('click', () => {
    playOn(Math.max(lead, from - AGAIN_MS))
    // This button has gone with the result.
    button.focus({ preventScroll: true })
  })

  paint(time, 0)
  return {
    own: () => time,
    start() {
      // Before the press the count runs as it ran before the crash. Someone who wants no motion sees it standing.
      if (still) {
        time = from
        show()
      } else play(lead, from, 0)
      button.disabled = false
      tape.ready()
    },
    scrub(t, ahead = 0) {
      held = t !== null
      if (t === null) show()
      else paint(t, ahead)
    },
    seek,
    finish() {
      if ('pressed' in stage.dataset && !('played' in stage.dataset)) played()
    },
    aim(part) {
      Object.assign(camera, part)
      room.style.setProperty('--seen', `${camera.look.toFixed(3)}deg`)
      room.style.setProperty('--turn', `${camera.turn.toFixed(3)}deg`)
      room.style.setProperty('--near', `${camera.near.toFixed(1)}px`)
      relight()
    },
    light,
    measure() {
      floor.measure()
      camera.look = parseFloat(getComputedStyle(world).getPropertyValue('--look'))
      relight()
    },
  }
}
