import './styles/tokens.css'
import './styles/base.css'
import './styles/stage.css'
import './styles/tape.css'
import './styles/room.css'
import './styles/road.css'
import './styles/space.css'
import './styles/entrance.css'
import { loadRun } from './data/run.ts'
import { enter } from './entrance.ts'
import { roadHtml } from './road/road.ts'
import { stageHtml } from './stage/render.ts'
import { momentOf } from './stage/tape.ts'
import { space } from './space/tilt.ts'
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

// WebKit runs this script also when a style sheet is still on its way. Every length of the scene comes from the styles.
async function styled(): Promise<boolean> {
  const sheets = [...document.querySelectorAll<HTMLLinkElement>('link[rel="stylesheet"]')]
  const loaded = (what: EventTarget): Promise<unknown> => new Promise((done) => what.addEventListener('load', done, { once: true }))
  const here = Promise.all(sheets.filter((link) => !link.sheet).map(loaded))
  // One that failed never loads. The page as a whole is done with it all the same.
  await Promise.race([here, document.readyState === 'complete' ? undefined : loaded(window)])
  // One value from the tokens and one from the stage: a sheet that failed is there too, but empty.
  const root = getComputedStyle(document.documentElement)
  return ['--time-lag', '--u'].every((name) => root.getPropertyValue(name) !== '')
}

async function open(): Promise<void> {
  let stage = document.querySelector<HTMLElement>('.stage')!
  const built = stage.dataset.run!
  // A link can name another run with ?run=<id>. Without it the page plays the run it was built with.
  const asked = new URLSearchParams(location.search).get('run') ?? built
  const [first, looks] = await Promise.all([loadRun(asked).catch(() => undefined), styled()])
  if (!looks) {
    notice(stage, 'The style sheet of this page could not be loaded, so the button cannot play the run.', { href: './', text: 'Load the page again' })
    return
  }
  let run = first
  if (!run && asked !== built) {
    run = await loadRun(built).catch(() => undefined)
    if (run) notice(stage, `The run "${asked}" could not be loaded. This is the run "${built}".`)
  }
  if (!run) {
    notice(stage, `The run "${built}" could not be loaded, so the button cannot play it.`, { href: './', text: 'Load the page again' })
    return
  }
  const repo = document.querySelector<HTMLElement>('.road')!.dataset.repo!
  if (run.id !== built) {
    const proof = stage.querySelector('.after a') !== null
    const [kernel, other, also] = ['.kernel', '.other', '.also'].map((part) => stage.querySelector(part)?.outerHTML ?? '') as [string, string, string]
    stage.outerHTML = stageHtml(run, repo, { proof, kernel, other, also })
    stage = document.querySelector<HTMLElement>('.stage')!
    const road = document.querySelector<HTMLElement>('.road')
    if (road) road.outerHTML = roadHtml(run, repo, { proof, notes: road.querySelector('.notes')?.outerHTML ?? '' })
    document.documentElement.toggleAttribute('data-sample', run.sample)
  }
  // With scripts the real server falls here too. The link has the name of its run.
  const real = stage.querySelector<HTMLAnchorElement>('.other .to-real')
  if (real) real.href = `./?run=${real.dataset.film!}`
  const scene = mount(stage, run, repo)
  space(run, scene)
  await enter(stage, scene)
  scene.start()
  // A link to a moment opens the replay there, and not at the words of the road that have its name without scripts.
  for (const name of ['silence', 'answer']) document.getElementById(name)?.removeAttribute('id')
  const played = run
  const linked = (): void => {
    const moment = momentOf(played, location.hash)
    if (moment === undefined) return
    window.scrollTo(0, 0)
    scene.seek(moment)
  }
  addEventListener('hashchange', linked)
  linked()
}

void open()
