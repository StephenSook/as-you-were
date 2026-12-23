// Wires the stage that the build wrote: one press plays the run once.
import type { Run, RunEvent } from '../data/run.ts'
import { replay } from './replay.ts'
import { shown, span, word } from './render.ts'

export function mount(stage: HTMLElement, run: Run): void {
  const count = stage.querySelector<HTMLElement>('.count')!
  const copies = stage.querySelectorAll<HTMLElement>('.deep')
  const button = stage.querySelector<HTMLButtonElement>('.crash')!
  const said = stage.querySelector<HTMLElement>('.said')!
  const { lead, from, to, standing } = span(run)
  const still = matchMedia('(prefers-reduced-motion: reduce)').matches

  // The light comes back out of the memory of each server.
  const ground = document.querySelector<HTMLElement>('.here')
  for (let i = 0; ground && i < run.servers; i++) {
    const flood = document.createElement('i')
    flood.className = 'flood'
    flood.style.setProperty('--at', String(i - (run.servers - 1) / 2))
    ground.prepend(flood)
  }

  let high = 0
  const show = (n: number): void => {
    // The number on the stage never goes back.
    if (n <= high) return
    high = n
    const text = shown(n)
    count.textContent = text
    for (const copy of copies) copy.dataset.n = text
  }

  const light = (state: 'running' | 'silent'): void => {
    stage.dataset.ground = state
    if (ground) ground.dataset.ground = state
  }

  const server = (n: number) => stage.querySelector<HTMLElement>(`.server[data-server="${n}"]`)
  const on = (e: RunEvent): void => {
    if (e.step === 'panic') light('silent')
    if (e.step === 'machine_runs') light('running')
    const el = server(e.server)
    if (!el) return
    if (e.step === 'panic') {
      el.dataset.state = 'down'
      el.querySelector('.panic')!.textContent = e.text
    }
    if (e.step === 'second_linux') el.dataset.state = 'second'
    if (e.step === 'full_server') el.dataset.full = ''
    if (e.step === 'protected') el.dataset.protected = ''
    el.querySelector('.does')!.textContent = word[e.step]
    said.textContent = `Server ${e.server}: ${word[e.step]}`
  }

  // Before the press the count runs as it ran before the crash. Someone who wants no motion sees it standing.
  const before = still ? undefined : replay(run, () => {}, { from: lead, to: from, count: show })
  if (still) show(standing)

  let pressed = false
  button.addEventListener('click', () => {
    if (pressed) return
    pressed = true
    stage.dataset.pressed = ''
    button.setAttribute('aria-disabled', 'true')
    before?.stop()
    show(standing)
    replay(run, on, {
      from,
      to,
      count: show,
      done: () => {
        stage.dataset.played = ''
      },
    })
  })
  button.disabled = false
}
