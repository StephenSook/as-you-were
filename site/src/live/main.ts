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
let left = 60 // So often it asks after the end of the plan, once a minute, as long as the last news are not there.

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
  let fault: string | undefined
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
  // Until the end of the plan it always asks again, also after a stop: the word of the last round can still be missing then.
  const again = Date.now() < end || (!(news?.state === 'ended' && news.judging === null) && left-- > 0)
  put('fault', fault ?? unreached(again))
  show()
  if (again) setTimeout(refresh, 60_000)
}

put('status', loading)
void refresh().then(() => setInterval(show, 1000))
