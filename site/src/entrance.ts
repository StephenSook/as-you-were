// The entrance. The memory of the machines is lit from the start and never moves. The servers come down around it, one blow
// for each word of the name. Then the count lands on the memory, and that blow lets the light out over the ground.
// It ends in exactly the stage that the style sheets draw: every value it set is taken away again.
import gsap from 'gsap'
import type { Scene } from './stage/stage.ts'

declare global {
  interface Window {
    // Written by the script in index.html.
    entrance: { since: number; hurry: boolean }
  }
}

// From the start of the page to the open stage. A page that loads slowly gets a faster entrance, not a later one.
const LASTS_MS = 1850
const AT_LEAST_MS = 600
const HURRY_MS = 220
const FONT_MS = 450
const WARM_MS = 1500

const wait = (ms: number): Promise<void> => new Promise((done) => setTimeout(done, Math.max(0, ms)))

// A graphics card needs a moment for each new way of drawing, once: up to 0.3 s were measured. So the parts that come later
// are drawn before the entrance for a few frames, as good as unseen. Then that moment is not in the middle of the crash.
async function warm(stage: HTMLElement, until: number): Promise<void> {
  const parts = [...stage.querySelectorAll<HTMLElement>('.server:first-child :is(.first, .second), .load')].map((el) => ({ el, was: el.style.cssText }))
  for (const { el } of parts) el.style.cssText += ';opacity:0.01;--up:0.3'
  const drawn = async (): Promise<void> => {
    for (let i = 0; i < 3 && !window.entrance.hurry; i++) await new Promise(requestAnimationFrame)
  }
  // A page in the background draws nothing.
  await Promise.race([drawn(), wait(until - performance.now())])
  for (const { el, was } of parts) el.style.cssText = was
}

export async function enter(stage: HTMLElement, scene: Scene): Promise<void> {
  const root = document.documentElement
  const { since } = window.entrance
  const playing = (): boolean => root.dataset.loader === 'playing' && root.dataset.entrance === 'full'
  if (!playing()) return
  // The name is set in the display type, so it waits for it, but not for long.
  const fonts = document.fonts.load('900 20px Anybody').catch(() => {})
  await Promise.all([Promise.race([fonts, wait(since + FONT_MS - performance.now())]), warm(stage, since + WARM_MS)])
  if (!playing()) return

  await new Promise<void>((done) => {
    const own = new Map([...document.querySelectorAll<HTMLElement>('.world [style]')].map((el) => [el, el.style.cssText]))
    const line = build(stage, scene)
    const hands = new AbortController()
    const end = (): void => {
      // The stage stands as it is before its parts may move by themselves again.
      root.dataset.entrance = 'still'
      for (const part of line.getChildren())
        for (const el of (part as gsap.core.Tween).targets<HTMLElement>()) if (el instanceof Element) el.style.cssText = own.get(el) ?? ''
      line.kill()
      stage.style.color = ''
      scene.aim({ turn: 0, near: 0 })
      scene.light(1)
      hands.abort()
      void stage.offsetWidth
      root.dataset.loader = 'done'
      delete root.dataset.entrance
      clearTimeout(guard)
      done()
    }
    const left = Math.max(AT_LEAST_MS, since + LASTS_MS - performance.now())
    // A page in the background draws nothing. The clock opens it all the same.
    const guard = setTimeout(end, left + 120)
    const hurry = (): void => {
      line.timeScale(Math.max(line.timeScale(), (line.duration() - line.time()) / (HURRY_MS / 1000)))
    }
    gsap.ticker.lagSmoothing(0)
    line.eventCallback('onComplete', end)
    line.timeScale(line.duration() / (left / 1000)).play()
    if (window.entrance.hurry) hurry()
    for (const name of ['keydown', 'pointerdown', 'wheel'] as const) addEventListener(name, hurry, { passive: true, signal: hands.signal })
  })
}

function build(stage: HTMLElement, scene: Scene): gsap.core.Timeline {
  const all = <T extends HTMLElement>(name: string): T[] => [...stage.querySelectorAll<T>(name)]
  const view = stage.querySelector<HTMLElement>('.view')!
  const servers = all('.server')
  const words = all('.name span')
  const height = stage.offsetHeight
  scene.aim({ turn: 0, near: 0 })

  // Where the name stands while it is large: each word over its own server, or the whole name over the one beam.
  const beam = stage.querySelector<HTMLElement>('.beam .front')!.getBoundingClientRect()
  const boxes = words.map((word) => word.getBoundingClientRect())
  const each = servers.length === words.length
  const widest = Math.max(...boxes.map((box) => box.width))
  const whole = boxes.at(-1)!.right - boxes[0]!.left
  const scale = each ? ((beam.width / servers.length) * 0.97) / widest : (beam.width * 0.96) / whole
  const large = boxes.map((box, i) => {
    const x = each
      ? beam.left + (beam.width / servers.length) * (i + 0.5) - (box.width * scale) / 2
      : beam.left + beam.width * 0.02 + (box.left - boxes[0]!.left) * scale
    return { x: x - box.left, y: beam.bottom - (box.height * scale) * 0.62 - (box.top + box.height / 2), scale }
  })

  const line = gsap.timeline({ paused: true })
  const FALL = 0.27
  const BEAT = 0.15
  const blow = (n: number): number => FALL + 0.05 + n * BEAT

  // The camera comes from near and from the side.
  const eye = { turn: -26, near: 380 }
  scene.aim(eye)
  scene.light(0)
  line.to(eye, { turn: 0, near: 0, duration: 0.86, ease: 'power3.out', onUpdate: () => scene.aim(eye) }, 0)

  servers.forEach((server, i) => {
    const slab = server.querySelectorAll('.first, .second')
    const at = blow(each ? i : i * 0.5)
    line.set(slab, { opacity: 1 }, at - FALL)
    line.fromTo(slab, { y: -height * 1.1 }, { y: 0, duration: FALL, ease: 'power2.in' }, at - FALL)
    line.to(slab, { y: -height * 0.008, duration: 0.04, ease: 'power1.out', yoyo: true, repeat: 1 }, at)
    line.fromTo(view, { y: height * 0.006 }, { y: 0, duration: 0.11, ease: 'power2.out', immediateRender: false }, at)
  })
  words.forEach((word, i) => {
    const at = blow(i)
    line.fromTo(word, { ...large[i], y: large[i]!.y - 16, opacity: 0 }, { y: large[i]!.y, opacity: 1, duration: 0.09, ease: 'power3.out' }, at)
  })

  // The name goes to its place, and what it stood on comes down: the beam with the count.
  const LAND = 1.2
  line.to(words, { x: 0, y: 0, scale: 1, duration: 0.34, ease: 'power3.inOut', stagger: 0.02 }, LAND - 0.42)
  const load = stage.querySelector('.load')!
  line.set(load, { opacity: 1 }, LAND - 0.3)
  line.fromTo(load, { y: -height * 1.15 }, { y: 0, duration: 0.3, ease: 'power2.in' }, LAND - 0.3)
  line.to(load, { y: -height * 0.007, duration: 0.05, ease: 'power1.out', yoyo: true, repeat: 1 }, LAND)
  line.fromTo(view, { y: height * 0.014 }, { y: 0, duration: 0.2, ease: 'elastic.out(1, 0.5)', immediateRender: false }, LAND)

  // The blow lets the light out of the memory.
  const sky = { light: 0 }
  const world = stage.closest<HTMLElement>('.world')!
  const shine = (): void => {
    scene.light(sky.light)
    stage.style.color = world.dataset.ground === 'running' ? 'var(--ink)' : ''
  }
  line.to(sky, { light: 1, duration: 0.42, ease: 'power1.in', onUpdate: shine }, LAND)
  line.to(all('.word'), { opacity: 1, duration: 0.12, ease: 'none' }, LAND + 0.02)
  line.fromTo('.stage h1', { y: -46, opacity: 0 }, { y: 0, opacity: 1, duration: 0.3, ease: 'power3.out' }, LAND + 0.24)
  line.fromTo('.stage .act', { y: 120, opacity: 0 }, { y: 0, opacity: 1, duration: 0.34, ease: 'back.out(1.5)' }, LAND + 0.18)
  line.to('.mark, .stage .label, .about, .also, .handed, .down, .tape', { opacity: 1, duration: 0.16, ease: 'none' }, LAND + 0.38)
  return line
}
