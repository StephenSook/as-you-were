// What the live page shows at one moment: the same news and the same time always give the same words. Every crash of the plan has its row.
import { end, slots, type News } from './data.ts'
import * as words from './words.ts'

const FRESH = 20 * 60_000 // ms. Older news is not called live, and does not say any more what happens now.
// ms after its time. The plan lets the order come 20 minutes late, and the round is over some minutes after it. What takes longer is not called played.
const PLAYED = 30 * 60_000
// The first crash of the plan that the judged commit does not have. It comes an hour before the hand-in closes (results/live-1/changes.txt says why).
const ONLY_HERE = Date.parse('2027-01-02T22:00:00Z')

export type Row = { word: string; numbers: string }

export function view(news: News | undefined, clock: number) {
  // The clock of the reader can be wrong. It is at least as late as the news says.
  const now = Math.max(clock, news?.at ?? 0)
  const fresh = news !== undefined && now - news.at < FRESH
  const over = now >= end || news?.state === 'ended'
  const status = over ? words.ended : !news ? words.none : !fresh ? words.stale(news.at) : news.state === 'paused' ? words.paused : words.live(news.at)

  const rounds = [...(news?.rounds ?? [])]
  // The last crash that the news tell of. After a stop none of the later ones is played.
  const told = Math.max(0, ...rounds.map(([slot]) => slot), news?.judging ?? 0)
  const numbers = (slot: number): string => {
    const one = news?.rounds.get(slot)
    return one && one.result !== 'NOT BEGUN' ? [words.wait(one.silence), words.open(one.open, one.total), words.lacking(one.missing)].join(', ') : ''
  }
  const word = (slot: number): string => {
    const one = news?.rounds.get(slot)
    if (one) return one.result
    if (news && (slot === news.playing || slot === news.judging)) return !fresh || now - slot >= PLAYED ? words.unheard : over ? words.judging : words.playing
    if (news?.stopped && slot > told) return slot > now ? words.willNotBePlayed : words.notPlayed
    if (slot > now) return words.planned
    // News from before this crash cannot know of it.
    return !news || slot > news.at ? words.unheard : words.missing
  }

  const crashed = rounds.filter(([, { result }]) => result !== 'NOT BEGUN')
  const of = (word: string): number => crashed.filter(([, { result }]) => result === word).length
  const [slot, last] = crashed.at(-1) ?? []
  const next = news && !over ? slots.find((slot) => slot > now) : undefined
  return {
    status,
    headline: over ? words.headlineEnded : words.page.headline,
    // It is left out when I stopped before the first of those crashes. The news go on after a stop, so their time does not say when that was.
    after: news?.stopped && told < ONLY_HERE ? '' : words.page.after,
    stopped: news?.stopped ? words.stopped(news.stopped) : '',
    paused: status === words.paused ? words.whyPaused : '',
    when: next ? words.utc(next) : '',
    countdown: next ? words.countdown(Math.ceil((next - now) / 1000)) : '',
    tally: news && crashed.length > 0 ? words.tally(crashed.length, of('HELD'), of('NOT HELD'), news.lost) : '',
    latest: slot && last ? { which: words.which(slot, last.result), numbers: numbers(slot), console: last.console.join('\n'), files: words.files(last.files) } : null,
    rows: slots.map((slot): Row => ({ word: word(slot), numbers: numbers(slot) })),
  }
}
