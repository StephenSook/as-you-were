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

type Face = { size: string; alt: string }

// What a page has to say of a picture before it is loaded: its size, and its own words for who cannot see it.
export function faceOf(svg: string): Face {
  const [, width, height] = /^<svg [^>]*\bwidth="(\d+)" height="(\d+)"/.exec(svg) ?? []
  const alt = /<desc[^>]*>([^<]+)<\/desc>/.exec(svg)?.[1]
  if (!width || !height || !alt) throw new Error('a picture of docs/pictures has no size or no words of its own')
  return { size: `width="${width}" height="${height}"`, alt: alt.replaceAll('"', '&quot;') }
}

export function movingHtml(run: Run, svg: Pictures): string {
  const at = run.samples.findIndex(([t], i) => i > 0 && t - run.samples[i - 1]![0] === run.pause_ms)
  const [before, after] = [run.samples[at - 1]![1], run.samples[at]![1]]
  const shows = [`answer ${shown(run.plain.samples.at(-1)![1])} is the last,`, `answer ${shown(after)} comes ${shown(run.pause_ms)} ms after answer ${shown(before)},`]
  const [wide, narrow] = [svg.wide, svg.narrow].map((text) => {
    const face = faceOf(text)
    if (!shows.every((words) => face.alt.includes(words))) throw new Error(`the moving picture does not show the rounds ${run.folder} and ${run.plain.folder}: ${face.alt}`)
    return face
  }) as [Face, Face]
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
