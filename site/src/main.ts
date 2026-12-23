import './styles/tokens.css'
import './styles/base.css'
import './styles/stage.css'
import './styles/room.css'
import './styles/road.css'
import './styles/space.css'
import './styles/entrance.css'
import { loadRun } from './data/run.ts'
import { enter } from './entrance.ts'
import { roadHtml } from './road/road.ts'
import { stageHtml } from './stage/render.ts'
import { roomy, space } from './space/tilt.ts'
import { mount } from './stage/stage.ts'

// Says above the stage what went wrong. The words are set as text, so a run id from the address cannot be markup.
function notice(stage: HTMLElement, text: string, link?: { href: string; text: string }): void {
  const box = document.createElement('p')
  box.className = 'notice'
  box.setAttribute('role', 'alert')
  box.append(text)
  if (link) {
    const a = document.createElement('a')
    a.href = link.href
    a.textContent = link.text
    box.append(' ', a)
  }
  stage.prepend(box)
}

async function open(): Promise<void> {
  let stage = document.querySelector<HTMLElement>('.stage')!
  const built = stage.dataset.run!
  // A link can name another run with ?run=<id>. Without it the page plays the run it was built with.
  const asked = new URLSearchParams(location.search).get('run') ?? built
  let run = await loadRun(asked).catch(() => undefined)
  if (!run && asked !== built) {
    run = await loadRun(built).catch(() => undefined)
    if (run) notice(stage, `The run "${asked}" could not be loaded. This is the run "${built}".`)
  }
  if (!run) {
    notice(stage, `The run "${built}" could not be loaded, so the button cannot play it.`, { href: './', text: 'Load the page again' })
    return
  }
  if (run.id !== built) {
    const proof = stage.querySelector('.after a') !== null
    stage.outerHTML = stageHtml(run, { proof })
    stage = document.querySelector<HTMLElement>('.stage')!
    const road = document.querySelector<HTMLElement>('.road')
    if (road) road.outerHTML = roadHtml(run, road.dataset.repo!, { proof })
    document.documentElement.toggleAttribute('data-sample', run.sample)
  }
  const scene = mount(stage, run)
  if (roomy()) space(run, scene)
  await enter(stage, scene)
  scene.start()
}

void open()
