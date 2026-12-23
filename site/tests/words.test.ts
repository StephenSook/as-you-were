// The words of the first screen that depend on what kind of run it shows.
import { readFileSync } from 'node:fs'
import { expect, test } from '@playwright/test'
import type { Run } from '../src/data/run.ts'
import { plainHtml } from '../src/evidence/page.ts'
import { headline, label } from '../src/stage/render.ts'

const run = (parts: Partial<Run>): Run => ({
  id: 'x', commit: '0', kept: '0', date_utc: '2026-12-20', servers: 3, real: false, virtax: true, clock: 'caller', pause_ms: 1, samples: [], sample_lines: [], silences: [], sample: false,
  events: [{ t_ms: 1, server: 1, step: 'panic', count: null, text: '', file: 'f', line: 1, kind: 'planted crash' }],
  ...parts,
})

test('a recorded run says when it was, on what, and that the crash was on purpose', () => {
  expect(label(run({}))).toBe('Recorded run, 20 December 2026, 3 virtual servers, real time. I crashed them on purpose.')
  expect(label(run({ servers: 1, real: true }))).toBe('Recorded run, 20 December 2026, 1 real server, real time. I crashed it on purpose.')
  expect(label(run({ servers: 1, virtax: false }))).toBe('Recorded run, 20 December 2026, 1 virtual server, real time. I crashed it on purpose. Own small program, not virtax.')
})

test('a crash that was not planted is not called one', () => {
  const [event] = run({}).events
  expect(label(run({ events: [{ ...event!, kind: 'recorded' }] }))).toBe('Recorded run, 20 December 2026, 3 virtual servers, real time.')
})

test('the made-up sample never calls itself recorded, real or crashed', () => {
  for (const servers of [1, 3]) {
    const text = label(run({ sample: true, servers, real: true }))
    expect(text).toBe(`Made-up sample of ${servers} server${servers === 1 ? '' : 's'}. Not a run.`)
    expect(text).not.toMatch(/recorded|real|crashed/i)
  }
})

test('the headline names virtax only when virtax ran, and says "all" only for more than two', () => {
  expect(headline({ servers: 1, virtax: true })).toBe('A virtax server crashes, and its machines go on.')
  expect(headline({ servers: 1, virtax: false })).toBe('Crash the server. The work goes on.')
  expect(headline({ servers: 2, virtax: true })).toBe('Crash both servers. The work goes on.')
  expect(headline({ servers: 3, virtax: true })).toBe('Crash all three servers. The work goes on.')
})

test('the limits are read as words, not as marks', () => {
  const html = plainHtml('# Limits\n\nIn work.\n\n- See [its page](https://example.org/a#b) & `vx [x](https://e.org)`. <!-- not a result: a note -->\n- 1 < 2 <!-- never closed')
  expect(html.split('\n')).toEqual([
    '<p>In work.</p>',
    '<ul>',
    '<li>See <a href="https://example.org/a#b">its page</a> &amp; <code>vx [x](https://e.org)</code>.</li>',
    '<li>1 &lt; 2 &lt;!-- never closed</li>',
    '</ul>',
  ])
  expect(plainHtml('[a](javascript:b)')).toBe('<p>[a](javascript:b)</p>')

  // The file of the repository has no form that this small reader does not know.
  const limits = plainHtml(readFileSync(new URL('../../docs/LIMITS.md', import.meta.url), 'utf8'))
  expect(limits).not.toMatch(/`|\]\(|&lt;!--|\*\*/)
  expect(limits.match(/<li>/g)!.length).toBeGreaterThan(5)
})
