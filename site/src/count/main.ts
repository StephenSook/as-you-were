import '../styles/tokens.css'
import '../styles/base.css'
import '../styles/evidence.css'
import '../styles/count.css'
import { ms, type Counts, type Edit, type Pair, type Recording, type Result, type Side } from './counter.ts'
import known from './recording.json'
import type { Reply, Request } from './worker.ts'

const get = <T extends HTMLElement = HTMLElement>(id: string): T => document.getElementById(id) as T
const format = new Intl.NumberFormat('en-US').format
const mb = (bytes: number): string => (bytes / 1e6).toFixed(1)
const [run, hint, verdict, board, bars, spoil] = ['run', 'hint', 'result', 'board', 'bars', 'spoil'].map((id) => get(id)) as [HTMLElement, HTMLElement, HTMLElement, HTMLElement, HTMLElement, HTMLElement]
const [probe, line, side, proof] = [get<HTMLInputElement>('probe'), get<HTMLInputElement>('line'), get<HTMLSelectElement>('side'), get<HTMLDetailsElement>('proof')]
const buttons = [run, ...spoil.querySelectorAll('button')]
const calm = matchMedia('(prefers-reduced-motion: reduce)')
const ready = hint.textContent
const pairs: Pair[] = []
let original: Result | undefined
let worker: Worker | undefined
let busy = false

function show(counts: Counts, starts: number): void {
  for (const [id, n] of Object.entries({ ...counts, starts })) {
    const field = get(id)
    field.textContent = format(n)
    field.classList.toggle('fault', id === 'starts' ? n > 1 : id !== 'lines' && n > 0)
  }
}

// The two silences of one crash, in words.
function inspect(number: number): void {
  const pair = pairs[number - 1]
  if (!pair) return
  const name = `Crash ${number} (${pair.server})`
  const [asks, listens] = [pair.asks, pair.listens].map((ns) => (ns ? `${format(ms(ns))} ms` : 'no match'))
  get('readout').textContent = name
  get('asks').textContent = asks!
  get('listens').textContent = listens!
  if (probe.disabled) return
  probe.value = String(number)
  probe.setAttribute('aria-valuetext', `${name}, asks ${asks}, listens ${listens}`)
  bars.querySelector('.selected')?.classList.remove('selected')
  bars.children[number - 1]?.classList.add('selected')
}

probe.oninput = () => inspect(probe.valueAsNumber)
probe.onpointermove = (event) => {
  if (probe.disabled || event.buttons) return
  const box = probe.getBoundingClientRect()
  inspect(1 + Math.floor(((event.clientX - box.left) * pairs.length) / box.width))
}

function draw(pair: Pair): void {
  pairs.push(pair)
  const column = document.createElement('div')
  for (const ns of [pair.asks, pair.listens]) {
    const bar = document.createElement('i')
    // Half the height is four seconds, for both.
    bar.style.height = `${(ns / 4_000_000_000) * 50}%`
    column.append(bar)
  }
  bars.append(column)
}

function clear(): void {
  pairs.length = 0
  bars.replaceChildren()
}

function wait(value: boolean): void {
  busy = value
  for (const button of buttons) button.setAttribute('aria-disabled', String(value))
  side.disabled = line.disabled = value
}

function choose(): void {
  const end = original![side.value as Side].last
  line.max = String(end)
  line.value = String(Math.ceil(end / 2))
}
side.onchange = choose

function problem(text: string): void {
  worker?.terminate()
  wait(false)
  board.hidden = proof.hidden = spoil.hidden = true
  hint.textContent = ready
  verdict.className = 'notice'
  verdict.textContent = text
}

function finish(result: Result, hashes: Recording): void {
  const again = original !== undefined
  if (!again) {
    original = result
    for (const name of ['asks', 'listens', 'panics'] as const) {
      get(`read-${name}`).textContent = hashes[name]
      get(`kept-${name}`).textContent = known[name]
    }
    proof.hidden = false
    spoil.hidden = result.faults > 0
    choose()
  }
  if (again || pairs.length !== result.pairs.length) {
    clear()
    result.pairs.forEach(draw)
  }
  board.hidden = false
  show(result.counts, result.starts)
  probe.max = String(pairs.length)
  probe.disabled = false
  inspect(probe.valueAsNumber)
  wait(false)
  hint.textContent = ready
  const { first, malformed } = result
  verdict.className = first ? 'failed' : 'passed'
  verdict.textContent = first
    ? `Line ${format(first.line)} ${first.reason} (${first.file === 'panics' ? 'panic times' : `caller ${first.file}`}).${malformed ? ` Lines with the wrong form: ${format(malformed)}.` : ''}`
    : `No. The caller got ${format(result.asks.lines)} lines by asking and ${format(result.listens.lines)} by listening, each once and in order, from one start of the machine.`
  // The buttons under it stay where they are when a shorter verdict comes.
  if (!first) get('outcome').style.minHeight = `${get('outcome').offsetHeight}px`
}

function ask(request: Request): void {
  wait(true)
  verdict.className = ''
  verdict.textContent = ''
  worker!.postMessage(request)
}

run.onclick = () => {
  if (busy) return
  worker?.terminate()
  original = undefined
  get('outcome').style.minHeight = ''
  clear()
  board.hidden = proof.hidden = spoil.hidden = true
  probe.disabled = true
  probe.value = '1'
  hint.textContent = 'Reading the recording.'
  worker = new Worker(new URL('./worker.ts', import.meta.url), { type: 'module' })
  worker.onerror = () => problem('The browser could not finish the count.')
  worker.onmessage = ({ data }: MessageEvent<Reply>) => {
    if ('problem' in data) problem(data.problem)
    else if ('result' in data) finish(data.result, data.hashes)
    else if ('loading' in data) {
      const { received, total } = data.loading
      hint.textContent = total === undefined
        ? `Loading the recording: ${mb(received)} MB so far.`
        : `Loading the recording: ${mb(received)} of ${mb(total)} MB.`
    } else {
      hint.textContent = 'Counting the lines.'
      if (calm.matches) return
      board.hidden = false
      draw(data.step.pair)
      inspect(pairs.length)
      show(data.step.counts, data.step.starts)
    }
  }
  ask({ folder: new URL('../hundred/', location.href).href })
}

for (const button of spoil.querySelectorAll('button'))
  button.onclick = () => {
    const kind = button.dataset.kind as Edit['kind'] | undefined
    if (busy || (kind && !line.reportValidity())) return
    proof.open = false
    hint.textContent = 'Counting the lines.'
    ask({ edit: kind && { kind, side: side.value as Side, line: line.valueAsNumber } })
  }
get('action').hidden = false
