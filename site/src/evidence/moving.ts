// The two rounds of the real server side by side on one clock: the moving picture of README.md. The build takes its files from
// docs/pictures as they are, and refuses them when they show other rounds than the charts under them.
import type { Run } from '../data/run.ts'
import { shown } from '../stage/render.ts'

export type Pictures = { wide: string; narrow: string }
export const drawn = { wide: 'moving.svg', narrow: 'moving-narrow.svg' }
// The build makes these two from them: the same picture without its movement.
export const still = { wide: 'still.svg', narrow: 'still-narrow.svg' }

export const stop = 'Stop the picture'
export const play = 'Play the picture'

const moves = '(prefers-reduced-motion: no-preference)'

export function stillOf(svg: string): string {
  if (svg.split(moves).length !== 2) throw new Error('the moving picture does not have all its movement in one place, so it cannot be stopped')
  return svg.replace(moves, 'not all')
}

export function movingHtml(run: Run, svg: Pictures): string {
  const at = run.samples.findIndex(([t], i) => i > 0 && t - run.samples[i - 1]![0] === run.pause_ms)
  const [before, after] = [run.samples[at - 1]![1], run.samples[at]![1]]
  const shows = [`answer ${shown(run.plain.samples.at(-1)![1])},`, `${shown(run.pause_ms)} ms pass between answers ${shown(before)} and ${shown(after)} `]
  const [wide, narrow] = [svg.wide, svg.narrow].map((text) => {
    const [, width, height] = /^<svg [^>]*\bwidth="(\d+)" height="(\d+)"/.exec(text) ?? []
    const alt = /<desc[^>]*>([^<]+)<\/desc>/.exec(text)?.[1] ?? ''
    if (!width || !shows.every((words) => alt.includes(words))) throw new Error(`the moving picture does not show the rounds ${run.folder} and ${run.plain.folder}: ${alt}`)
    return { size: `width="${width}" height="${height}"`, alt: alt.replaceAll('"', '&quot;') }
  }) as [{ size: string; alt: string }, { size: string; alt: string }]
  // Who asked for less movement gets the still one by name. A file in a page does not hear of that wish in every browser.
  const [phone, less] = ['(max-width: 640px)', '(prefers-reduced-motion: reduce)']
  return `<figure class="moving">
<picture>
<source media="${less} and ${phone}" srcset="../pictures/${still.narrow}" ${narrow.size}>
<source media="${less}" srcset="../pictures/${still.wide}" ${wide.size}>
<source media="${phone}" srcset="../pictures/${drawn.narrow}" ${narrow.size}>
<img src="../pictures/${drawn.wide}" ${wide.size} loading="lazy" alt="${wide.alt}">
</picture>
<button type="button">${stop}</button>
</figure>
`
}
