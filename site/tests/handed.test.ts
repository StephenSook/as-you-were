import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { expect, test } from '@playwright/test'
import { handedIn } from '../src/data/handed.ts'
import type { Long } from '../src/data/run.ts'
import { alsoHtml, handedHtml, hundredHtml } from '../src/stage/render.ts'

const root = join(import.meta.dirname, '..', '..')
const readme = readFileSync(join(root, 'README.md'), 'utf8')
const facts = () => JSON.parse(readFileSync(join(root, 'results', 'facts.json'), 'utf8')) as Parameters<typeof handedIn>[0]
const at = (path: string): string => `x/${path}`

test('what the pages say of the build that is handed in is what its facts and the README say', () => {
  const handed = handedIn(facts(), readme, at)
  expect(readme).toContain(`\`${handed.lab}\` = \`${handed.twin}\``)
  expect(readme).toContain(`[${handed.rounds.value} of ${handed.rounds.n}](results/rented-11/README.md) rounds of a trial`)
  expect(readme).toContain(`[${handed.ways.value} of ${handed.ways.n}](results/rented-12/README.md)`)
  expect(readme).toContain(`[${handed.third.value} of ${handed.third.n}](results/rented-13/README.md) rounds`)
  // The page says beside it how long the callers waited there, as the README does, and each number leads to its own line.
  const [first, second] = handed.third.waits
  expect(readme).toMatch(new RegExp(`On the third server callers waited [\\d.]+ to ${first.value} seconds after the first crash of a round, and [\\d.]+ to ${second.value} after the second`))
  for (const [{ href, value }, id] of [[handed.third, 'rounds-held'], [first, 'first-asks-s'], [second, 'second-asks-s'], [handed.third.back, 'second-back']] as const) {
    const [file, line] = href.slice(2).split('#L') as [string, string]
    expect(readFileSync(join(root, file), 'utf8').split('\n')[Number(line) - 1]).toContain(`"id": "rented-13-${id}", "value": ${value}`)
  }
  // The link of the trial leads to the line that holds its count.
  const [file, line] = handed.rounds.href.slice(2).split('#L') as [string, string]
  expect(readFileSync(join(root, file), 'utf8').split('\n')[Number(line) - 1]).toContain('"id": "rented-11-rounds-held", "value": 10')
  expect(handed.hundred).toEqual({ went: 93, open: 7, href: 'x/results/rented-4/README.md#a-third-count-and-seven-rounds-that-it-does-not-decide' })
  // It stands in the place of the count of an earlier build, in as many lines.
  for (const [html, rows] of [[alsoHtml({} as Long, handed), 4], [hundredHtml({} as Long, handed), 2]] as const) {
    expect(html).toContain('<a href="evidence/#handed-in">')
    expect(html.match(/<span>/g)).toHaveLength(rows)
    expect(html.replace(/<[^>]*>/g, '')).toBe('The build I hand in held 10 of 10 and 50 of 50 rounds, and 23 of 25 crashes')
  }
  expect(handedHtml(handed)).toBe('<p class="handed"><a href="evidence/#handed-in">My entry: 10 of 10 and 50 of 50 rounds, 23 of 25 crashes</a></p>')
  expect(handedHtml(null)).toBe('')
})

test('the build stops when one of them says something else', () => {
  const change = (id: string, to: object) => ({ ...facts(), [id]: { ...facts()[id]!, ...to } })
  // A count that got worse is told, and hidden by no words.
  expect(handedIn(change('rented-12-oops-held', { value: 4 }), readme, at).ways.value).toBe(22)
  expect(() => handedIn(change('rented-12-oops-held', { commit: 'f'.repeat(40) }), readme, at)).toThrow('the facts name another one')
  expect(() => handedIn(change('rented-11-rounds-held', { n: 9 }), readme, at)).toThrow('the pages say ten rounds')
  expect(() => handedIn(change('rented-13-first-asks-s', { commit: 'f'.repeat(40) }), readme, at)).toThrow('the facts name another one')
  expect(() => handedIn(change('rented-13-rounds-held', { n: 49 }), readme, at)).toThrow('fifty rounds on a third server')
  expect(() => handedIn(change('rented-13-second-back', { value: 49 }), readme, at)).toThrow('worked again after each second crash')
  expect(handedIn(change('rented-13-rounds-held', { value: 49 }), readme, at).third.value).toBe(49)
  expect(() => handedIn(facts(), readme.replace('leaves 7 undecided', 'leaves some undecided'), at)).toThrow('does not say how')
  expect(() => handedIn(facts(), readme.replace('lab ids: ', ''), at)).toThrow('does not say how')
})
