// What the live page reads and what it says of it, without a browser. live-example.json and live-stopped.json are made by tests/live/now.py, and
// tests/live/test_now.py holds them together: so both sides speak of the same file.
import { readFileSync } from 'node:fs'
import { expect, test } from '@playwright/test'
import { newsURL, readNews, slots } from '../src/live/data.ts'
import { view } from '../src/live/view.ts'
import example from './live-example.json' with { type: 'json' }
import halted from './live-stopped.json' with { type: 'json' }

type Its = Record<string, unknown> & { rounds: Record<string, unknown>[] }
const its = (more: object = {}): Its => ({ ...structuredClone(example), ...more })
const at = Date.parse(example.at_utc)
const MINUTE = 60_000
const said = (value: Its, clock = at + MINUTE) => view(readNews(value), clock)
const words = (value: Its, clock?: number) => said(value, clock).rows.map(({ word }) => word)
const utc = (ms: number) => new Date(ms).toISOString().replace('.000Z', 'Z')

test('the page asks the repository to which push.sh sends', () => {
  const [, repo] = /LIVE_REPO:-git@github\.com:([^}]+)\.git\}/.exec(readFileSync(new URL('../../tests/live/push.sh', import.meta.url), 'utf8'))!
  expect(newsURL).toBe(`https://raw.githubusercontent.com/${repo}/main/now.json`)
})

test('each crash of the plan has its row, with its word and its numbers', () => {
  expect(slots).toHaveLength(33)
  expect(words(its())).toEqual(['HELD', 'LOST', 'NOT HELD', 'NOT BEGUN', 'being played', ...Array(28).fill('planned')])
  expect(said(its()).rows.map(({ numbers }) => numbers).slice(0, 5)).toEqual([
    'longest silence 2.03 s, 3 of 3 connections open, 0 confirmed numbers missing',
    'longest silence not known, 2 of 3 connections open, missing numbers not known',
    'longest silence 3.50 s, 3 of 3 connections open, 0 confirmed numbers missing', '', ''])
  expect(said(its()).tally).toBe('Rounds begun so far: 3. HELD: 1. NOT HELD: 1. LOST: 1.')
  // The last crash is the last one that came: the round after it did not begin, and the next one is still played.
  expect(said(its()).latest).toMatchObject({ which: '2027-01-01 16:00 UTC: NOT HELD', console: example.rounds[2]!.console.join('\n') })
})

test('a crash that is due says "no news" until news of its time come, then "being played", then its word, or "no result" when it was never begun', () => {
  const [before, slot] = [its({ playing: null, at_utc: utc(slots[4]! - MINUTE) }), slots[4]!]
  expect(words(before, slot - 1)[4]).toBe('planned')
  expect(words(before, slot)[4]).toBe('no news')
  expect(words(its(), slot + 11 * MINUTE)[4]).toBe('being played')
  expect(words(its({ playing: null }), slot + 11 * MINUTE)[4]).toBe('no result')
  const done = its({ playing: null })
  done.rounds.push({ ...done.rounds[0], slot_utc: utc(slot), files: 'results/live-1/round-5' })
  expect(words(done)[4]).toBe('HELD')
})

test('old news are not called live, and do not say that a round is played now', () => {
  expect(said(its(), at + 20 * MINUTE - 1).status).toBe('Live, last news 20:10 UTC')
  const old = said(its(), at + 20 * MINUTE)
  expect([old.status, old.rows[4]!.word, old.rows[1]!.word]).toEqual(['No news since 2027-01-01 20:10 UTC', 'no news', 'LOST'])
  expect(said(its({ state: 'paused' }), at + 20 * MINUTE)).toMatchObject({ status: 'No news since 2027-01-01 20:10 UTC', paused: '' })
})

test('a round is played, or judged after a stop, for 30 minutes at most, also while fresh news still name it', () => {
  const [slot, late] = [slots[4]!, 30 * MINUTE]
  for (const more of [{}, { state: 'ended', stopped: 'three rounds were lost', playing: null, judging: example.playing }]) {
    const word = (after: number) => words(its({ ...more, at_utc: utc(slot + after - MINUTE) }), slot + after)[4]
    expect(word(late - 1000)).toMatch(/^being (played|judged)$/)
    expect(word(late)).toBe('no news')
  }
})

test('a pause and a stop say why', () => {
  expect(said(its({ state: 'paused' }))).toMatchObject({ status: 'Paused', stopped: '', when: '2027-01-01 22:00 UTC' })
  expect(said(its({ state: 'paused' })).paused).toContain('My own computer does not answer.')
  const stop = said(halted as Its, Date.parse(halted.at_utc) + MINUTE)
  expect(stop).toMatchObject({ status: 'Ended', stopped: 'I stopped the crashes: two rounds in a row were lost.', paused: '', when: '', countdown: '' })
  expect(stop.tally).toBe('Rounds begun so far: 3. HELD: 1. NOT HELD: 0. LOST: 2.')
  // The time of the fourth one has gone by since. It was not played, and none after it will be.
  expect(stop.rows.map(({ word }) => word)).toEqual(['HELD', 'LOST', 'LOST', 'not played: I stopped', ...Array(29).fill('will not be played: I stopped')])
})

test('once it has ended nothing is being played: the round without a word is being judged, and a slot missed before it has no result', () => {
  const stop = { state: 'ended', stopped: "a safety check failed: the server's hardware reported a fault", playing: null, judging: example.playing }
  expect(words(its(stop))).toEqual(['HELD', 'LOST', 'NOT HELD', 'NOT BEGUN', 'being judged', ...Array(28).fill('will not be played: I stopped')])
  expect(words(its({ ...stop, rounds: example.rounds.slice(0, 3) }))[3]).toBe('no result')
  // A day later the word is still missing, because no news came any more.
  expect(words(its(stop), at + 24 * 60 * MINUTE)[4]).toBe('no news')
  // Also when the reading of the file had let it through, and when only the clock says that all is over.
  for (const [more, clock] of [[{ state: 'ended', stopped: 'x' }, at], [{}, Date.parse('2027-01-04T06:00:00Z')]] as const)
    expect(view({ ...readNews(its()), ...more, at: clock }, clock).rows.map(({ word }) => word)).not.toContain('being played')
})

const crashes = 'I crash a real server every two hours.'
const crashed = 'I crashed a real server every two hours, until I stopped.'

test('the headline says that I crash a server as long as I do, and that I did once it has ended', () => {
  const end = Date.parse('2027-01-04T06:00:00Z')
  for (const [value, clock] of [[its(), at], [its({ state: 'paused' }), at], [its(), at + 60 * MINUTE], [its(), end - 1]] as const) expect(said(value, clock).headline).toBe(crashes)
  for (const [value, clock] of [[halted as Its, at], [its(), end]] as const) expect(said(value, clock).headline).toBe(crashed)
  expect([view(undefined, end - 1).headline, view(undefined, end).headline]).toEqual([crashes, crashed])
})

test('that later results are only on this page is said until a stop before 2 January, 22:00 UTC, and not after it', () => {
  const line = 'The hand-in closes on 2 January at 22:59 UTC. Crashes from 22:00 UTC on that day are not in the commit that is judged: their results are only on this page and in its data file.'
  const [first, before] = [Date.parse('2027-01-02T22:00:00Z'), Date.parse('2027-01-02T20:00:00Z')]
  // The news go on after a stop, so their own time does not say when it was. The last crash that was played does.
  const stop = (last: number, now: number, more: object = {}): Its =>
    its({ at_utc: utc(now), state: 'ended', stopped: 'three rounds were lost', playing: null, lost: 0, rounds: [{ ...example.rounds[0], slot_utc: utc(last), files: `results/live-1/round-${slots.indexOf(last) + 1}` }], ...more })
  for (const value of [its(), its({ state: 'paused' })]) expect(said(value).after).toBe(line)
  expect(view(undefined, at).after).toBe(line)
  for (const now of [before + MINUTE, first + 20 * 60 * MINUTE]) expect(said(stop(before, now), now).after).toBe('')
  expect(said(stop(first, first + MINUTE), first + MINUTE).after).toBe(line)
  expect(said(stop(before, first + MINUTE, { judging: utc(first) }), first + MINUTE).after).toBe(line)
  // The plan came to its end by itself.
  expect(said(stop(slots[32]!, slots[32]! + 10 * MINUTE, { stopped: null }), slots[32]! + 10 * MINUTE).after).toBe(line)
})

test('at the end of the plan it has ended, whatever the last news say, and without news it says so', () => {
  const end = Date.parse('2027-01-04T06:00:00Z')
  const last = said(its(), end)
  expect([last.status, last.when, last.rows.at(-1)!.word]).toEqual(['Ended', '', 'no news'])
  expect(view(undefined, end).status).toBe('Ended')
  expect(view(undefined, slots[1]! - 1)).toMatchObject({ status: 'No news', when: '', tally: '', latest: null })
  expect(view(undefined, slots[1]! - 1).rows.map(({ word }) => word).slice(0, 3)).toEqual(['no news', 'planned', 'planned'])
})

test('a clock of the reader that is behind hides no result', () => {
  expect(words(its(), slots[0]! - 60 * MINUTE)).toEqual(words(its(), at))
  expect(said(its(), 0).countdown).toBe('01:50:00')
})

test('a file that says something else than now.py can say is refused as a whole', () => {
  expect(() => readNews(its())).not.toThrow()
  const [one, two] = [example.rounds[0]!, example.rounds[1]!]
  const round = (more: object): object => ({ rounds: [{ ...one, ...more }, ...example.rounds.slice(1)] })
  const wrong: Record<string, unknown> = {
    'no object': 'x', 'null': null, 'a list': [its()], 'one field more': its({ note: 1 }), 'one field less': (({ playing, ...rest }) => rest)(its()), 'no word of what is judged': (({ judging, ...rest }) => rest)(its()),
    'another schema': its({ schema: 2 }), 'an unknown state': its({ state: 'ok' }), 'no time': its({ at_utc: 'now' }), 'a day that is none': its({ at_utc: '2027-02-30T18:10:00Z' }),
    'a time with a zone': its({ at_utc: '2027-01-01T20:10:00+00:00' }), 'an empty reason': its({ state: 'ended', stopped: ' ' }), 'stopped and still live': its({ stopped: 'x' }),
    'a hidden loss': its({ lost: 0 }), 'a loss too many': its({ lost: 2 }), 'a loss as text': its({ lost: '1' }), 'rounds that are no list': its({ rounds: {} }), 'a round that is null': its({ rounds: [null], lost: 0 }),
    'a round twice': its({ rounds: [one, one], lost: 0 }), 'rounds out of order': its({ rounds: [two, one] }), 'a round of no slot': its(round({ slot_utc: '2027-01-01T12:00:01Z' })),
    'a round of the future': its({ at_utc: '2027-01-01T17:59:59Z', playing: null }), 'a round with one field more': its(round({ note: 1 })), 'another word': its(round({ result: 'WON' })),
    'a count that is none': its(round({ connections_total: 2.5 })), 'more open than there are': its(round({ connections_open: 4 })), 'a time below 0': its(round({ longest_silence_ms: -1 })),
    'a console that is text': its(round({ console: 'x' })), 'a line that is a number': its(round({ console: [1] })), 'files elsewhere': its(round({ files: 'https://example.org/' })),
    'held with a number missing': its(round({ confirmed_missing: 1 })), 'held with a connection closed': its(round({ connections_open: 2 })), 'held without its wait': its(round({ longest_silence_ms: null })),
    'a connection that ended, and no loss': its(round({ result: 'NOT HELD', connections_open: 2 })), 'a number that is missing, and no loss': its(round({ result: 'NOT HELD', confirmed_missing: 1 })),
    'not begun with numbers': its({ rounds: [{ ...one, result: 'NOT BEGUN' }], lost: 0 }), 'played and judged': its({ playing: one.slot_utc }), 'played before its time': its({ playing: '2027-01-01T22:00:00Z' }),
    'played at no slot': its({ playing: '2027-01-01T20:00:01Z' }), 'played after the end': its({ state: 'ended', stopped: 'x' }), 'judged and still live': its({ playing: null, judging: example.playing }),
    'judged twice': its({ state: 'ended', stopped: 'x', playing: null, judging: one.slot_utc }), 'played as a word': its({ playing: true }),
  }
  for (const [what, value] of Object.entries(wrong)) expect(() => readNews(value), what).toThrow()
})
