import '../styles/tokens.css'
import '../styles/base.css'
import '../styles/evidence.css'
import { plot } from './chart.ts'

// The reading under the pointer: the answer nearest in time, or the silence.
const chart = document.querySelector<SVGSVGElement>('svg.chart')
const readout = document.querySelector<HTMLElement>('.readout')
const probe = chart?.querySelector<SVGGElement>('.probe')
const rows = [...document.querySelectorAll('table.rows tbody tr')].map((tr) => {
  const [time, count] = [...tr.querySelectorAll('td')].map((td) => td.textContent ?? '')
  return { t: Number(time!.replaceAll(',', '')), n: Number(count!.replaceAll(',', '')), time: time!, count: count! }
})

if (chart && readout && probe && rows.length > 1) {
  const from = Number(chart.dataset.t0)
  const to = Number(chart.dataset.t1)
  const [low, high] = [Number(chart.dataset.y0), Number(chart.dataset.y1)]
  const line = probe.querySelector('line')!
  const dot = probe.querySelector('circle')!

  const show = (clientX: number): void => {
    const frame = chart.getBoundingClientRect()
    const px = ((clientX - frame.left) / frame.width) * chart.viewBox.baseVal.width
    const t = from + ((px - plot.left) / (plot.right - plot.left)) * (to - from)
    const before = rows.findLast((row) => row.t <= t) ?? rows[0]!
    const after = rows.find((row) => row.t > t)
    // Inside a hole of more than one step there was no answer.
    const silent = after !== undefined && after.t - before.t > 150 && t > before.t
    const x = plot.left + ((before.t - from) / (to - from)) * (plot.right - plot.left)
    const y = plot.bottom - ((before.n - low) / (high - low)) * (plot.bottom - plot.top)
    const mark = String(silent ? Math.min(Math.max(px, plot.left), plot.right) : x)
    probe.removeAttribute('hidden')
    line.setAttribute('x1', mark)
    line.setAttribute('x2', mark)
    dot.setAttribute('cx', String(x))
    dot.setAttribute('cy', String(y))
    readout.textContent = silent
      ? `No answer. The last one was ${before.count} at ${before.time} ms.`
      : `${before.time} ms: ${before.count}`
  }
  chart.addEventListener('pointermove', (e) => show(e.clientX))
  chart.addEventListener('pointerdown', (e) => show(e.clientX))
  chart.addEventListener('pointerleave', () => {
    probe.setAttribute('hidden', '')
    readout.textContent = ''
  })
}
