// Every word of the live page. vite.config.ts writes those of `page` into it, and view.ts and main.ts show the others.
// Two things come with the data, as they are: the lines of the console, and the reason of a stop (WHYS in tests/live/now.py).
export const page = {
  title: 'A real server crashes every two hours: As You Were, live',
  description: 'I crash the Linux of a rented server on a public schedule. This page shows what became of the machines on it.',
  name: 'As You Were',
  pages: 'Other pages',
  how: 'How it works',
  proof: 'The proof',
  code: 'Code',
  headline: 'I crash a real server every two hours.',
  scriptsOff: 'With scripts off, this page shows only the schedule.',
  scriptMissing: 'The script of this page could not be loaded, so it shows only the schedule.',
  next: 'Next planned crash:',
  left: 'in',
  delay: 'News can reach this page up to 10 minutes late.',
  latest: 'Last recorded crash',
  console: "The server's console",
  schedule: 'Crash schedule',
  planLink: 'My plan, with the meaning of each word',
  changesLink: 'What I added to it',
  after: 'The hand-in closes on 2 January at 22:59 UTC. Crashes from 22:00 UTC on that day are not in the commit that is judged: their results are only on this page and in its data file.',
  time: 'Time (UTC)',
  result: 'Result',
}

// The headline once it has ended.
export const headlineEnded = 'I crashed a real server every two hours, until I stopped.'

// What stands in the row of a crash. The first four come with the data.
export const results = ['HELD', 'NOT HELD', 'LOST', 'NOT BEGUN'] as const
export const planned = 'planned'
export const playing = 'being played'
export const judging = 'being judged'
export const unheard = 'no news'
export const missing = 'no result'
export const notPlayed = 'not played: I stopped'
export const willNotBePlayed = 'will not be played: I stopped'

export const date = (ms: number) => new Date(ms).toISOString().slice(0, 16).replace('T', ' ')
export const utc = (ms: number) => `${date(ms)} UTC`

// The one line at the top.
export const loading = 'Reading the news'
export const none = 'No news'
export const live = (at: number) => `Live, last news ${utc(at).slice(11)}`
export const stale = (at: number) => `No news since ${utc(at)}`
export const paused = 'Paused'
export const ended = 'Ended'

export const whyPaused = 'My own computer does not answer. It signs the logins on the console, and without the console I order no crash.'
export const stopped = (why: string) => `I stopped the crashes: ${why}.`
export const unreadable = 'The data is not readable'
export const unreached = (again: boolean) => `The data could not be loaded.${again ? ' This page tries again every minute.' : ''}`

export const which = (slot: number, result: string) => `${utc(slot)}: ${result}`
export const tally = (crashes: number, held: number, notHeld: number, lost: number) => `Rounds begun so far: ${crashes}. HELD: ${held}. NOT HELD: ${notHeld}. LOST: ${lost}.`
export const files = (path: string) => `The raw files come into ${path} when the judging is over.`
export const wait = (ms: number | null) => (ms === null ? 'longest silence not known' : `longest silence ${(ms / 1000).toFixed(2)} s`)
export const open = (its: number | null, total: number) => (its === null ? 'open connections not known' : `${its} of ${total} connections open`)
export const lacking = (numbers: number | null) => (numbers === null ? 'missing numbers not known' : `${numbers} confirmed numbers missing`)
export const countdown = (seconds: number) => [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60].map((n) => String(n).padStart(2, '0')).join(':')
