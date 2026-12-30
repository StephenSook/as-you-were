import '../styles/tokens.css'
import '../styles/base.css'
import '../styles/evidence.css'
import '../styles/live.css'
import { end, newsURL, readNews, type News } from './data.ts'
import { view } from './view.ts'
import { loading, unreached, unreadable } from './words.ts'

const get = (id: string): HTMLElement => document.getElementById(id)!
const rows = [...document.querySelectorAll('tbody td')]
let news: News | undefined

// Only ever text: nothing that comes with the data can become a part of the page. What has not changed is not written again, so that it is
// read out only once.
function say(field: Element, text: string): void {
  if (field.textContent !== text) field.textContent = text
}

// A field without words is not there.
function put(id: string, text: string): void {
  say(get(id), text)
  get(id).hidden = !text
}

function show(): void {
  const its = view(news, Date.now())
  for (const id of ['headline', 'status', 'stopped', 'paused', 'after', 'tally'] as const) put(id, its[id])
  say(get('when'), its.when)
  say(get('countdown'), its.countdown)
  get('next').hidden = !its.when
  for (const id of ['which', 'numbers', 'console', 'files'] as const) put(id, its.latest?.[id] ?? '')
  get('latest').hidden = !its.latest
  its.rows.forEach(({ word, numbers }, i) => {
    const [first, second] = rows[i]!.children
    say(first!, word)
    say(second!, numbers)
    ;(rows[i] as HTMLElement).dataset.word = word
  })
}

async function refresh(): Promise<void> {
  let fault = unreached
  try {
    const answer = await fetch(newsURL, { cache: 'no-store', credentials: 'omit', redirect: 'error', referrerPolicy: 'no-referrer', signal: AbortSignal.timeout(15_000) })
    if (!answer.ok) throw new Error(String(answer.status))
    const text = await answer.text()
    fault = unreadable
    const its = readNews(JSON.parse(text))
    fault = ''
    // The host can hand out an older file after a newer one.
    if (!news || its.at >= news.at) news = its
  } catch {
    // What was read before stays, and the line at the top says how old it is.
  }
  put('fault', fault)
  show()
  // Also after a stop: the word of the last round can still be missing then.
  if (Date.now() < end) setTimeout(refresh, 60_000)
}

put('status', loading)
void refresh().then(() => setInterval(show, 1000))
