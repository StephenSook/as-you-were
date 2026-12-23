import './styles/tokens.css'
import './styles/base.css'
import './styles/stage.css'
import { loadRun } from './data/run.ts'
import { stageHtml } from './stage/render.ts'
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
    document.documentElement.toggleAttribute('data-sample', run.sample)
  }
  mount(stage, run)
}

void open()
