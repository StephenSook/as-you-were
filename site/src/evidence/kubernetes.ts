// What a small Kubernetes saw when the server under it crashed: both counts, and the picture that docs/pictures has of one round of each kind.
import { linesOf } from '../data/link.ts'
import { buildIn } from '../data/release.ts'
import type { Counted, Watched } from '../data/run.ts'
import { buildOf, plainOf, shown } from '../stage/render.ts'
import { faceOf, type Pictures } from './moving.ts'

export const kubernetes = { wide: 'kubernetes.svg', narrow: 'kubernetes-narrow.svg' }

export function kubernetesHtml(watched: Watched, svg: Pictures, repo: string): string {
  const link = (one: Counted, of: Counted): string => `<a href="${linesOf(repo, one)}">${shown(one.value)} of ${shown(of.value)}</a>`
  const { plain, folder, kept, id } = watched
  // The name of each round has to stand in the picture, or it shows other ones. The picture is of recorded rounds, so the sample has none.
  for (const { folder: of } of [watched, plain])
    for (const text of [svg.wide, svg.narrow]) if (!text.includes(of.split('/').at(-1)!)) throw new Error(`the picture of Kubernetes does not name the round ${of}`)
  const [wide, narrow] = [faceOf(svg.wide), faceOf(svg.narrow)]
  return `<section id="${id}" data-tally="${id}">
<h2>A small Kubernetes in the machines</h2>
<p>K3s ran in two machines of one virtual server, and I crashed the Linux of that server. With my change (${watched.sample ? buildOf(watched) : `an earlier build, ${buildIn(watched)}`}) Kubernetes saw no change of a node or a pod in ${link(watched.unchanged, watched.of)} crashes, and the open sessions of its users went on in ${link(watched.went_on, watched.of)}.</p>
<p>${plainOf(plain)}: ${link(plain.unchanged, plain.of)}, and ${link(plain.went_on, plain.of)}. There Kubernetes got well by itself, but every container was started again.</p>
${watched.sample ? '' : `<figure class="drawn">
<picture>
<source media="(max-width: 640px)" srcset="../pictures/${kubernetes.narrow}" ${narrow.size}>
<img src="../pictures/${kubernetes.wide}" ${wide.size} loading="lazy" alt="${wide.alt}">
</picture>
</figure>
<p class="small">The picture has one round of each kind. <a href="${repo}/tree/${kept}/${folder.split('/').slice(0, -1).join('/')}">All rounds</a></p>
`}</section>`
}
