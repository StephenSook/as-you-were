// SPDX-License-Identifier: Apache-2.0
// Asks for /stream once and listens to that one answer until it ends. It never asks a second time: a new connection would hide
// the end of the old one. It runs beside the page, because a browser slows the clocks of a page that nobody looks at.
const OWN = 100
// Whoever hears nothing for this long, in ms, calls the connection lost. An open end alone says nothing: the path can be cut
// without a word to either side.
const GIVEN_UP = 120_000
let last = 0
let longest = 0
let number = 0
let hole = 0
let slept = 0
let quiet = 0
let over = false
let listening = false
let mine = null
let reader = null

function end(why) {
  if (over) return
  over = true
  listening = false
  reader?.cancel().catch(() => {})
  postMessage({ ended: why, number, mine, since: Math.round((performance.now() - last) / 1000) })
}

// The browser's own clock beside it. When that stands still too, the browser slept, and the silence says nothing of the machine.
let own = performance.now()
setInterval(() => {
  const now = performance.now()
  hole = Math.max(hole, now - own)
  quiet += Math.min(now - own, 10 * OWN)
  own = now
  if (!listening) return
  postMessage({ silent: now - last })
  if (quiet > GIVEN_UP) end('nothing came for two minutes')
}, OWN)

const bytes = (hex) => Uint8Array.from(hex.match(/../g), (two) => parseInt(two, 16))
const hex = (buffer) => Array.from(new Uint8Array(buffer), (one) => one.toString(16).padStart(2, '0')).join('')

// The machine drew a secret for this visitor in its memory and gave the end of a chain of hashes that begins there. After each
// panic it shows the link before. One that leads to the last link comes from somebody who has what that memory held.
async function check(said) {
  if (!mine) {
    mine = { number: said.number, end: said.link, link: said.link, fitted: 0, survived: 0 }
  } else {
    // Only a page that came over https, or from this computer, may count hashes.
    if (crypto.subtle && said.link) {
      let back = bytes(said.link)
      for (let n = mine.survived; n < said.survived; n += 1) back = await crypto.subtle.digest('SHA-256', back)
      if (hex(back) !== mine.link) return end('the machine did not know the secret of this connection any more')
      mine.fitted += said.survived - mine.survived
      mine.link = said.link
    }
    mine.survived = said.survived
  }
  if (!over) postMessage({ mine })
}

let checks = Promise.resolve()

function heard(line, now) {
  if (over) return
  const said = JSON.parse(line)
  if (said.n !== number + 1) return end(`answer ${said.n} came after ${number}`)
  number = said.n
  hole = Math.max(hole, now - own)
  const gap = now - last
  if (hole > 1000) slept += 1
  else longest = Math.max(longest, gap)
  hole = 0
  quiet = 0
  last = now
  if (said.mine) checks = checks.then(() => check(said.mine)).catch((error) => end(error.message))
  postMessage({ number, longest, slept, silent: 0, gap, state: said.state })
}

async function listen() {
  const reply = await fetch('/stream', { cache: 'no-store' })
  if (reply.status === 503) return postMessage({ full: (await reply.text()).startsWith('one address') ? 'yours' : 'all' })
  if (!reply.ok) throw new Error(`the machine said ${reply.status}`)
  reader = reply.body.getReader()
  const text = new TextDecoder()
  let rest = ''
  last = performance.now()
  quiet = 0
  listening = true
  postMessage({ opened: Date.now() })
  while (!over) {
    const { done, value } = await reader.read()
    if (done) throw new Error('it was closed by the other side')
    const now = performance.now()
    const parts = (rest + text.decode(value, { stream: true })).split('\n\n')
    rest = parts.pop()
    for (const part of parts) if (part.startsWith('data: ')) heard(part.slice(6), now)
  }
}

listen().catch((error) => end(error.message))
