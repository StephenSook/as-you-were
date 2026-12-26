// SPDX-License-Identifier: Apache-2.0
// Listens to what the servers' consoles say. That comes from the computer around the servers, over a connection of its own. This
// one may be opened again as often as it ends: nothing on the page is counted over it.
// A word comes twice a second. After so many ms without one the connection is given up and another one asked for.
const GIVE_UP = 10000
const pause = (ms) => new Promise((done) => setTimeout(done, ms))

async function listen(address) {
  const stop = new AbortController()
  let timer = setTimeout(() => stop.abort(), GIVE_UP)
  const reply = await fetch(address, { cache: 'no-store', credentials: 'omit', signal: stop.signal })
  if (!reply.ok) throw new Error(`it came as ${reply.status}`)
  const reader = reply.body.getReader()
  const text = new TextDecoder()
  let rest = ''
  for (;;) {
    const { done, value } = await reader.read()
    clearTimeout(timer)
    if (done) return
    timer = setTimeout(() => stop.abort(), GIVE_UP)
    const parts = (rest + text.decode(value, { stream: true })).split('\n\n')
    rest = parts.pop()
    // The page's clock and this one began at different moments, so the time of day goes along.
    for (const part of parts) if (part.startsWith('data: ')) postMessage({ at: performance.timeOrigin + performance.now(), lines: JSON.parse(part.slice(6)).lines })
  }
}

onmessage = async ({ data }) => {
  for (;;) {
    await listen(data).catch(() => {})
    await pause(2000)
  }
}
