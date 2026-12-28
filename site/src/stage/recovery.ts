import type { Recovery } from '../data/run.ts'
import { shown } from './render.ts'

// The first part is what is left of the crash when the last answer has come: until the server's other processors are told to stop.
// The panic can have come before it, so this part is not named after the crash.
export const words: Record<Recovery['step'], string> = {
  stop: 'All processors stop',
  linux: 'Second Linux starts',
  told: 'virtax is told',
  drives: 'Drives return',
  storage: 'Storage starts',
  network: 'Network returns',
  goes: 'Machine goes on',
  answer: 'Answer on its way',
}

const duration = ({ min_ms, max_ms }: Recovery) =>
  `${shown(min_ms)}${min_ms === max_ms ? '' : ` to ${shown(max_ms)}`} ms`

export function onBeam(stage: HTMLElement, parts: Recovery[], pause: number) {
  const beam = stage.querySelector<HTMLButtonElement>('.recovery')!
  const label = beam.querySelector('.part')!
  const wait = beam.querySelector('.wait')!
  const pieces = [...beam.querySelectorAll('.strip i')]
  const log = stage.querySelector('[role="log"]')!
  const all = parts.length

  // While the caller waits, the left end says how long that has been. Afterwards the comma of the count hangs there, so
  // the time that a step took stands behind its name.
  function show(i: number, silent: number | null = null): void {
    const part = parts[i]
    wait.textContent = silent === null ? '' : `silent for ${shown(silent)} ms`
    label.textContent = !part ? `Answered after ${shown(pause)} ms` : silent === null ? `${words[part.step]}: ${duration(part)}` : words[part.step]
    pieces.forEach((piece, n) => {
      piece.toggleAttribute('data-now', n === i)
      piece.toggleAttribute('data-later', n > i)
    })
  }

  // Inspection changes only the caption and highlight. The count keeps its own time.
  let selected = all
  function review(i: number): void {
    selected = (i + all + 1) % (all + 1)
    show(selected)
  }
  beam.addEventListener('click', () => review(selected + 1))
  beam.addEventListener('keydown', (event) => {
    if (event.key === 'ArrowRight') review(selected + 1)
    else if (event.key === 'ArrowLeft') review(selected - 1)
    else if (event.key === 'Escape') review(all)
    else return
    event.preventDefault()
  })
  beam.addEventListener('blur', () => review(all))

  let announced = 0
  return (index: number | null, silent: number | null): void => {
    beam.hidden = index === null
    beam.disabled = index !== all
    if (index === null) return
    beam.setAttribute('aria-hidden', String(beam.disabled))
    selected = all
    show(index, silent)
    // Several steps can fit between two frames. Append each once, even if the reader scrolls back.
    for (; announced <= index && announced < all; announced++) {
      const line = document.createElement('p')
      const { step } = parts[announced]!
      line.dataset.part = step
      line.textContent = words[step]
      log.append(line)
    }
  }
}
