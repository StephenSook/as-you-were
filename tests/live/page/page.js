// SPDX-License-Identifier: Apache-2.0
// Shows what hears.js heard. Every number here is counted or measured in this browser, or came from the machine on that one
// answer. When something is over or not known, the page says that.
const at = (id) => document.getElementById(id)
const root = document.documentElement
const say = (id, text) => {
  const node = at(id)
  if (node.textContent !== text) node.textContent = text
}
const two = (n) => String(Math.floor(n)).padStart(2, '0')
const clock = (s) => `${Math.floor(s / 60)}:${two(s % 60)}`
const long = (s) => {
  const [d, h, m] = [Math.floor(s / 86400), Math.floor(s / 3600) % 24, Math.floor(s / 60) % 60]
  if (d) return `${d} d ${h} h`
  if (h) return `${h} h ${m} min`
  return m ? `${m} min ${Math.floor(s % 60)} s` : `${Math.floor(s)} s`
}
const day = new Intl.DateTimeFormat('en-GB', { timeZone: 'UTC', day: 'numeric', month: 'long' })
const utc = (epoch, seconds) => {
  const d = new Date(epoch * 1000)
  return `${two(d.getUTCHours())}:${two(d.getUTCMinutes())}${seconds ? `:${two(d.getUTCSeconds())}` : ''} UTC`
}
const many = (n) => n.toLocaleString('en-US')
const times = (n) => (n === 1 ? 'once' : n === 2 ? 'twice' : `${many(n)} times`)
const panics = (n) => `${many(n)} ${n === 1 ? 'panic' : 'panics'}`
const second = (ms) => `${(ms / 1000).toFixed(ms < 1000 ? 2 : 1)} s`

// A silence is shown from here on, in ms. The loop outside counts as silent itself when it said nothing for so long, in s.
const QUIET = 450
const LOST = 100
// What each visitor has here is one connection only when nothing on its way ends it. Then nothing makes https of it either: the
// machine speaks http.
const direct = () => state?.loop?.way === 'tcp' && location.protocol === 'http:'
const thing = () => (direct() ? 'connection' : 'stream')
const heard = { number: 0, longest: 0, slept: 0, silent: 0, opened: 0, since: 0, mine: null }
let state = null
let got = 0
let over = null
// The last silences that this browser measured, and how long the one of the last panic was.
let silences = []
let cost = null
// The second stream, from the computer around the servers: when it last came, and the panic that it told of. Without a word for
// LATE ms it is late, and then nothing is said about a server from it.
const LATE = 2000
const beside = { worker: null, asked: 0, heard: null, server: null, when: 0, lines: [] }
let fell = null

const WORDS = {
  steady: ['Runs this page', 'Ready'],
  back: ['Panicked. Its second Linux runs this page', 'Ready'],
  moving: ['Panicked. This page is moving out', 'This page is moving in'],
  restarting: ['Runs this page', 'Restarts after its panic'],
}

function servers(loop) {
  const words = WORDS[loop.phase]
  for (const name of ['A', 'B']) {
    const runs = loop.on === name
    const crashed = (loop.phase !== 'steady' && loop.phase !== 'restarting' && runs) || fell?.server === name
    const box = document.querySelector(`[data-server=${name}]`)
    box.toggleAttribute('data-crashed', crashed)
    box.toggleAttribute('data-off', loop.phase === 'restarting' && !runs)
    say(`word-${name}`, fell?.server === name ? 'Panicked' : words[runs ? 0 : 1])
    if (loop.died?.server === name) box.querySelector('.panic').textContent = loop.died.panic
    if (fell?.server === name) box.querySelector('.panic').textContent = fell.text
  }
  root.dataset.on = loop.phase === 'moving' ? (loop.on === 'A' ? 'B' : 'A') : loop.on
}

function show() {
  requestAnimationFrame(show)
  const now = performance.now()
  if (over) return over === 'full' && state ? told(now) : undefined
  const quiet = heard.silent > QUIET
  root.toggleAttribute('data-quiet', quiet)
  const count = many(heard.number)
  if (count.length !== at('count').textContent.length) root.style.setProperty('--digits', String(heard.number).length + count.length * 0.1)
  say('count', count)
  if (!heard.opened) return
  const { mine } = heard
  if (mine) {
    say('headline', `${direct() ? 'Connection' : 'Stream'} ${many(mine.number)} is yours, open since ${utc(heard.opened / 1000, true)}.`)
    say('open', `Panics it survived: ${many(mine.survived)}`)
    say('fact-secret', mine.fitted ? `Still there after ${panics(mine.fitted)}, checked in your browser` : mine.survived ? 'Not checked: this browser counts hashes only for a page that came over https' : 'Drawn in the memory of the machine when you came')
  }
  say('fact-open', `One request, sent ${long((now - heard.since) / 1000)} ago. ${count} lines of its answer came, and none is missing`)
  say('fact-silent', second(heard.longest) + (heard.slept ? `. Not counted: ${heard.slept} in which this browser slept` : ''))
  const late = consoles(now)
  if (fell) {
    say('clock', `Server ${fell.server}'s Linux has died`)
    say('under', quiet ? `Silent for ${second(heard.silent)}. ${fell.text}` : fell.cost ? `Your browser heard nothing for ${second(fell.cost)}, then the numbers went on.` : fell.text)
  } else if (quiet) {
    say('clock', `Silent for ${second(heard.silent)}`)
    say('under', `Your browser hears nothing from the machine${late === null ? '' : late ? ', and nothing from the consoles of its servers' : '. The consoles of its servers show no panic'}.`)
  }
  if (state) told(now, quiet || fell)
}

// Whether the second stream is late, or null when there is none.
function consoles(now) {
  if (!beside.worker) return null
  const silent = now - (beside.heard ?? beside.asked)
  const late = silent > LATE
  say('fact-consoles', !late ? 'On a second connection, as they write' : `${beside.heard === null ? 'Not one word' : 'Nothing'} for ${long(silent / 1000)}. So a panic shows here when the machine tells of it`)
  // The machine should have told of it long ago. What the page then shows is what the machine says.
  if (fell && now - fell.heard > 60000) {
    fell = null
    if (state.loop) servers(state.loop)
  }
  return late
}

// Lines that a server's console just wrote. A panic stands until the machine tells of it too.
function wrote(lines) {
  const died = state?.loop?.died
  for (const { server, text, at: when, ago } of lines) {
    // One that the machine told of already, or one from before this page asked.
    if (ago > 20 || (died?.server === server && when < died.at + 30)) continue
    if (beside.server !== server || text.includes('Trigger a crash')) Object.assign(beside, { server, when, lines: [] })
    beside.lines.push(text)
    const panic = text.match(/Kernel panic - .*/)?.[0]
    if (panic) fell = { server, when, text: panic, heard: beside.heard, cost: null }
  }
  if (!fell) return
  if (state.loop) servers(state.loop)
  at('died').hidden = false
  say('died-when', `Console of server ${fell.server}, ${utc(beside.when, true)}`)
  say('died-lines', beside.lines.join('\n'))
}

function losses({ lost, near, opened, unheard }) {
  const since = state?.loop?.since
  say('fact-lost', `${many(lost)} of ${many(opened)}${lost && since ? ` since ${utc(since)}, ${day.format(since * 1000)}` : ''}${lost ? `, ${many(near)} of them around a panic` : ''}${unheard ? `. ${many(unheard)} more reports came from addresses with many` : ''}`)
}

// What the machine said of itself and of the loop outside.
function told(now, quiet) {
  const { look, loop, tally } = state
  const { last } = tally
  say('fact-all', last ? `${many(last.open)} open, ${many(last.on)} went on${last.ended ? `, ${many(last.ended)} ended before` : ''}` : 'No panic so far')
  losses(tally)
  say('fact-memory', look.ever_bad ? `${look.ever_bad} wrong pieces were found in it` : `${look.still + look.busy / 256} MiB, looked at ${times(look.times)}, never wrong`)
  if (!loop) {
    if (!quiet) say('clock', 'No panic is planned')
    return
  }
  const age = state.age + (now - got) / 1000
  say('since', `${panics(loop.crashes)} since ${utc(loop.since)}, ${day.format(loop.since * 1000)}`)
  if (over) say('headline', loop.crashes ? `The Linux under this page panicked ${times(loop.crashes)}. The page goes on.` : 'The Linux under this page will panic soon.')
  if (quiet) return
  if (loop.stopped) {
    say('clock', 'No more panics')
    say('under', `The loop that crashes the servers ended at ${utc(loop.stopped.at)}: ${loop.stopped.why}`)
  } else if (age > LOST) {
    say('clock', 'The loop is silent')
    say('under', `Whoever crashes the servers has said nothing for ${long(age)}, so the servers are shown as they were then. This machine still runs.`)
  } else {
    const left = loop.next_in === null ? null : loop.next_in - age
    say('clock', left === null ? 'Next panic when both are ready' : left > 0 ? `Next panic in ${clock(left)}` : 'Next panic any moment')
    say('under', cost === null ? 'It comes by the clock. There is no button for it.' : `Your browser heard nothing for ${second(cost)} at the last one, then the numbers went on.`)
  }
}

function take(said) {
  const before = state?.loop
  state = said
  got = performance.now()
  const { loop } = said
  at('made-up').hidden = !said.made_up
  for (const one of document.querySelectorAll('[data-thing]')) one.textContent = thing()
  if (heard.opened && before && loop?.crashes > before.crashes) {
    const its = silences.filter((one) => one.at > got - (loop.ago + 1) * 1000)
    cost = its.length ? Math.max(...its.map((one) => one.ms)) : null
  }
  if (loop?.died?.server === fell?.server && loop?.died?.at > fell?.when - 5) fell = null
  if (said.console && !beside.worker) {
    beside.worker = new Worker('/beside.js')
    beside.asked = got
    beside.worker.onmessage = ({ data }) => {
      beside.heard = data.at - performance.timeOrigin
      if (!over) wrote(data.lines)
    }
    beside.worker.postMessage(said.console)
    at('consoles').hidden = false
  }
  if (!loop) return
  at('words').hidden = false
  servers(loop)
  at('died').hidden = !loop.died
  if (loop.died) {
    say('died-when', `Console of server ${loop.died.server}, ${utc(loop.died.at, true)}`)
    say('died-lines', loop.died.lines.join('\n'))
  }
  // Said only of a way that somebody has measured, and never against what this browser itself sees of it.
  say('way', direct() ? 'Your connection ends in the machine. Everything between the two only forwards packets.' : loop.way === 'proxy'
    ? "Your connection ends at the host's proxy, which holds one of its own to the machine. That one is the one that goes on." : '')
  at('way').hidden = Boolean(over) || !at('way').textContent
  at('film').hidden = !loop.film
  if (loop.film) at('film').href = loop.film
}

// Without a place this page asks again and again, each time with a new request. It says so, and it counts nothing.
async function asks(full) {
  const [short, why] = {
    all: ['Every place to listen is taken', 'so many browsers listen already'],
    yours: ['Your address has no place left to listen', 'so many browsers at your address listen already'],
  }[full]
  at('way').hidden = true
  say('count', '')
  say('open', short)
  say('fact-open', `None: ${why}. This page asks anew every five seconds instead`)
  say('fact-silent', 'Not measured')
  say('fact-secret', 'None: only who has a place to listen gets one')
  for (;;) {
    try {
      const reply = await fetch('/state', { cache: 'no-store', signal: AbortSignal.timeout(4000) })
      if (!reply.ok) throw new Error(`the machine said ${reply.status}`)
      take(await reply.json())
      over = 'full'
    } catch {
      // What stands here is from an earlier answer, and it is not carried on.
      over = 'full, and no answer'
      say('headline', 'This page gets no answer.')
      at('words').hidden = true
      say('clock', 'No answer')
      say('under', `The question that ended at ${utc(Date.now() / 1000, true)} got none. This page asks on.`)
    }
    await new Promise((done) => setTimeout(done, 5000))
  }
}

// The one answer is over. From here on new connections are asked, and the page says so: they show whether the machine is there.
async function ended({ ended: why, since }) {
  over = why
  const { mine } = heard
  const silent = performance.now() - (since ?? 0) * 1000
  root.dataset.over = ''
  root.removeAttribute('data-quiet')
  const when = utc(Date.now() / 1000, true)
  say('clock', `This ${thing()} is lost`)
  say('under', `At ${when}, after ${many(heard.number)} answers: ${why}`)
  // What stood here was true until now. Nothing of it is known any more.
  say('fact-open', `It ended at ${when}`)
  say('fact-secret', mine?.fitted ? `It was still there after ${panics(mine.fitted)}` : 'Not known any more')
  say('headline', mine ? `You have lost ${thing()} ${many(mine.number)}.` : `This page has lost its ${thing()}.`)
  say('open', mine?.survived ? `It survived ${panics(mine.survived)}, then it was lost` : 'It is lost')
  at('words').hidden = true
  const start = state && state.boot + state.run
  let counted = null
  for (;;) {
    let word
    try {
      const reply = await fetch('/state', { cache: 'no-store', signal: AbortSignal.timeout(4000) })
      const said = await reply.json()
      losses(said.tally)
      word = !start ? 'The machine answers a new request.' : said.boot + said.run === start
        ? `The machine answers a new request, and it is the same one: only this ${thing()} was lost.`
        : 'A machine answers a new request, but it was started anew. The one that this page came from is lost.'
      if (mine && !counted && said.boot + said.run === start) {
        const seconds = Math.round((performance.now() - silent) / 1000)
        const report = await fetch(`/lost/${mine.number}/${mine.end}/${seconds}`, { cache: 'no-store', signal: AbortSignal.timeout(4000) })
        counted = report.ok ? 'It is counted as lost, for all to see.' : 'The machine did not count it.'
        if (report.ok) losses({ ...said.tally, ...(await report.json()) })
      }
      if (counted) word += ` ${counted}`
    } catch {
      word = 'The machine does not answer a new request either.'
    }
    at('notice').hidden = false
    say('notice', word)
    await new Promise((done) => setTimeout(done, 5000))
  }
}

const hears = new Worker('/hears.js')
hears.onerror = () => over ?? ended({ ended: 'the part of this page that listens did not start' })
hears.onmessage = ({ data }) => {
  if (over) return
  if (data.full) {
    over = 'full'
    return asks(data.full)
  }
  if (data.ended) {
    heard.mine = data.mine ?? heard.mine
    return ended(data)
  }
  if (data.opened) Object.assign(heard, { opened: data.opened, since: performance.now() })
  for (const key of ['number', 'longest', 'slept', 'silent', 'mine']) if (key in data) heard[key] = data[key]
  if (fell && data.gap > QUIET) fell.cost = Math.max(fell.cost ?? 0, data.gap)
  if (data.gap > QUIET) silences = [...silences.slice(-9), { ms: data.gap, at: performance.now() }]
  if (data.state) take(data.state)
}
show()
