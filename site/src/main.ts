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

async function open(): Promise<void> {
  let stage = document.querySelector<HTMLElement>('.stage')!
  const built = stage.dataset.run!
  // A link can name another run with ?run=<id>. Without it the page plays the run it was built with.
  const asked = new URLSearchParams(location.search).get('run') ?? built
  const run = await loadRun(asked)
  if (asked !== built) {
    const proof = stage.querySelector('.after a') !== null
    stage.outerHTML = stageHtml(run, { proof })
    stage = document.querySelector<HTMLElement>('.stage')!
    const road = document.querySelector<HTMLElement>('.road')
    if (road) road.outerHTML = roadHtml(run, road.dataset.repo!)
    document.documentElement.toggleAttribute('data-sample', run.sample)
  }
  const start = mount(stage, run)
  if (roomy()) space(run)
  await enter(stage)
  start()
}

void open()
