import assert from 'node:assert/strict'
import { test } from '@playwright/test'
import type { Run, Tally } from '../src/data/run.ts'
import { evidenceHtml } from '../src/evidence/page.ts'

test('the four evidence links show the text as written', () => {
  const said = (name: string) => ({ text: `<b>${name}</b>`, path: name, kept: 'abc', line: 1 })
  const count = { value: 1, path: 'counts', kept: 'abc', line: 1, to: 1, unit: '' }
  const series = { version: 'test', servers: 1, rounds: count, went_on: count, of: count }
  const jobs: Tally = {
    ...series, id: 'jobs', folder: 'jobs', kept: 'abc', real: false, sample: true, writes: null, longest: null, plain: null,
    jobs: { place: said('place'), lost: [], cause: said('cause'), unjudged: { ...count, value: 0, why: [] } },
  }
  const round = {
    ...series, real: true, date_utc: '2026-01-01', machine: { n: 1, of: 1 }, console: { lines: [] },
    events: [{ step: 'panic', t_ms: 50, server: 1 }], samples: [[0, 1], [100, 2]], sample_lines: [1, 2],
  }
  const wait = { ...said('wait'), ms: 100 }
  const run = {
    ...round, id: 'one', caller: said('caller'), on_server: { value: 3 }, third: said('third'),
    silences: [[0, 100]], pause_ms: 100,
    plain: {
      ...round, role: 'control', same: null, lost: { text: 'lost', t_ms: 100 }, again: { text: 'again' },
      anew: { least: wait, most: wait },
    },
  } as unknown as Run
  const svg = '<svg width="1" height="1"><desc>answer 2 is the last, answer 2 comes 100 ms after answer 1,</desc></svg>'
  const pictures = { wide: svg, narrow: svg }
  const html = evidenceHtml({
    series: [run, jobs], session: null, repo: 'repo', limits: '', file: (path) => path, kernels: [],
    watched: null, moving: pictures, kubernetes: pictures, changed: [], tryCommand: null,
  })
  const names = ['caller', 'cause', 'third', 'wait']
  assert.deepEqual(names.filter((name) => !html.includes(`#L1">&lt;b&gt;${name}&lt;/b&gt;</a>`)), [])
  assert(!html.includes('<b>'))
})
