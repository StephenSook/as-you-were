// The words of the first screen that depend on what kind of run it shows.
import { readFileSync } from 'node:fs'
import { expect, test } from '@playwright/test'
import type { Counted, Run, Tally, Watched } from '../src/data/run.ts'
import { plainHtml } from '../src/evidence/page.ts'
import { alone, alsoHtml, crashOf, headline, intro, label, outcome, pressHtml, says, waits, watchedHtml, whose, wordOf } from '../src/stage/render.ts'

const run = (parts: Partial<Run>): Run => ({
  date_utc: '2026-12-20', servers: 3, real: false, cpu: 'AMD EPYC Processor', machine: { n: 1, of: 8 }, sample: false, samples: [] as Run['samples'],
  events: [{ t_ms: 1, server: 1, step: 'panic', count: null, text: '', file: 'f', line: 1, kind: 'planted crash' }],
  ...parts,
} as Run)
const one = { n: 1, of: 1 }
const counted = (value: number) => ({ value }) as Counted

test('only a wait that the judges have in ms is called the longest one, for the seconds of a row were rounded before', () => {
  const beside = (text: string): string => {
    const more = { went_on: counted(3), of: counted(3), plain: { version: 'v0.1.19', went_on: counted(0), of: counted(3) } }
    return alsoHtml([run(more as Partial<Run>), run({ ...more, id: 'real', real: true, servers: 1, machine: one, longest: { text } } as Partial<Run>)]).replace(/<[^>]*>/g, '')
  }
  expect(beside('2,029 ms')).toContain('3 of 3 times, silent for 2,029 ms at most. ')
  expect(beside('about 2.3 s')).toContain('3 of 3 times, silent for about 2.3 s. ')
})

test('beside the headline stand the count and the waits of the latest series of that crash', () => {
  const more = { of: counted(3), plain: { version: 'v0.1.19', went_on: counted(0), of: counted(3) } }
  const films = [run({ ...more, went_on: counted(3) } as Partial<Run>), run({ ...more, went_on: counted(3), id: 'real', real: true, servers: 1, machine: one, longest: { text: '2,029 ms' } } as Partial<Run>)]
  const [short, long, same] = [{ ms: 1860, text: '1,860 ms' }, { ms: 3450, text: '3,450 ms' }, { ms: 2000, text: '2,000 ms' }]
  const beside = (shortest: object, longest: object, like = 'real'): string =>
    alsoHtml([{ like, id: 'later', went_on: counted(5), of: counted(6), shortest, longest } as Tally, ...films]).replace(/<[^>]*>/g, '')
  expect(beside(short, long)).toContain('Real server: 5 of 6 times, silent for 1,860 to 3,450 ms. virtax v0.1.19 alone: 0 of 3')
  // How it went with virtax alone stands there too, once every round of that says it.
  const anew = { least: { ms: 65061 }, most: { ms: 68384 } }
  films[1]!.plain = { ...films[1]!.plain, anew } as Run['plain']
  expect(beside(short, long)).toContain('Real server: 5 of 6 times, silent for 1,860 to 3,450 ms. virtax alone: 0 of 3, connection lost, a new one after 65 to 68 s')
  expect(beside(same, same)).toContain('5 of 6 times, silent for 2,000 ms at most. ')
  expect(beside({ ms: 1900, text: 'about 1.9 s' }, { ms: 3500, text: 'about 3.5 s' })).toContain('5 of 6 times, silent for about 3.5 s. ')
  expect(beside(short, long, 'three')).toContain('3 of 3 times, silent for 2,029 ms at most. ')
})

test('under the real server stands what a Kubernetes saw, and on a small screen the same in two lines', () => {
  const more = { went_on: counted(3), of: counted(3), plain: { version: 'v0.1.19', went_on: counted(0), of: counted(3) } }
  const films = [run(more as Partial<Run>), run({ ...more, id: 'real', real: true, servers: 1, machine: one, longest: { text: '2,029 ms' } } as Partial<Run>)]
  const watched = { id: 'k', unchanged: counted(4), went_on: counted(3), of: counted(5), plain: { version: 'vx 0.1.19', unchanged: counted(1), went_on: counted(0), of: counted(6) } } as Watched
  expect(alsoHtml(films)).not.toContain('Kubernetes')
  const [, said] = alsoHtml(films, watched).split('<a class="to-kubernetes" href="evidence/#k">')
  expect(said!.replace(/<[^>]*>/g, '')).toBe('Kubernetes on virtual servers: no change of a node or a pod in 4 of 5. virtax alone: 1 of 6')
  expect(watchedHtml(watched).replace(/<[^>]*>/g, '')).toBe('Kubernetes on virtual servers: no change of a node or a pod in 4 of 5. virtax alone: 1 of 6')
})

test('over the button stands who counts, and that the second Linux is in the server that crashed', () => {
  const said = (parts: Partial<Run>): string => intro(run(parts)).replace(/<[^>]*>/g, '')
  const number = 'The number: answers of one virtual machine, counted by a caller. '
  expect(said({})).toBe(`${number}When a server's Linux panics, a second Linux in the same server takes over. Its machines keep their memory.`)
  expect(said({ servers: 1, machine: one })).toBe(`${number}When the server's Linux panics, a second Linux in the same server takes over. The machine keeps its memory.`)
  expect(said({ servers: 1 })).toMatch(/When the server's .* Its machines keep their memory\.$/)
})

test('a recorded run says when it was, on what, and that the crash was on purpose', () => {
  expect(label(run({}))).toBe('Recorded run, 20 December 2026, 3 virtual servers on AMD. I crashed them on purpose. Shown: first run, machine 1.')
  expect(label(run({ servers: 1, real: true, cpu: 'Intel(R) Xeon(R)', machine: one }))).toBe('Recorded run, 20 December 2026, 1 real server on Intel. I crashed it on purpose. Shown: the first run.')
  const caller = { text: 'in the same data centre', path: 'results/x/README.md', line: 9, kept: 'c' }
  expect(label(run({ servers: 1, real: true, machine: one, caller }))).toBe('Recorded run, 20 December 2026, 1 real server on AMD. I crashed it on purpose. The caller was another server in the same data centre. Shown: the first run.')
  // A processor that does not say its maker is not given one.
  expect(label(run({ cpu: 'QEMU Virtual CPU' }))).toContain('3 virtual servers. ')
})

test('once the run is played, the line says which answer came after the silence, whose it was, and how long the silence was', () => {
  const data = { pause_ms: 1938, silences: [[62, 2000]], samples: [[1, 1070], [62, 1071], [2000, 1072]], events: [{ ...run({}).events[0]!, t_ms: 70 }] } as unknown as Partial<Run>
  expect(waits(run(data))).toBe('Waiting for answer 1,072')
  expect(whose(run(data))).toBe('First run, machine 1: answer 1,072 after 1,938 ms.')
  expect(whose(run({ ...data, machine: one }))).toBe('First run: answer 1,072 after 1,938 ms.')
  expect(label(run(data), whose(run(data)))).toMatch(/^Recorded run, .* on purpose\. First run, machine 1: answer 1,072 after 1,938 ms\.$/)
  // The made-up sample says of itself only that it is one.
  expect(label(run({ ...data, sample: true }), whose(run(data)))).toBe('Made-up sample of 3 servers. Not a run.')
})

test('for three servers it says that a fourth one stays up', () => {
  const storage = { text: 'fourth server, with the pool, stays up', path: 'docs/CLUSTER-TEST.md', line: 9, kept: 'c' }
  expect(label(run({ storage }))).toBe('Recorded run, 20 December 2026, 3 virtual servers on AMD. I crashed them on purpose. A fourth, with the shared storage, stays up. Shown: first run, machine 1.')
  expect(label(run({ storage, sample: true }))).toBe('Made-up sample of 3 servers. Not a run.')
})

test('the button says that it plays a recording in real time, and on the made-up sample it does not', () => {
  const said = (parts: Partial<Run>): string => pressHtml(run(parts)).replace(/<[^>]*>/g, '')
  expect(said({})).toBe('Crash all three Recorded, in real time')
  expect(said({ servers: 1 })).toBe('Crash it Recorded, in real time')
  expect(said({ sample: true })).toBe('Crash all three')
})

test('a crash that was not planted is not called one', () => {
  const [event] = run({}).events
  expect(label(run({ events: [{ ...event!, kind: 'recorded' }] }))).not.toMatch(/crashed|purpose/)
})

test('the made-up sample never calls itself recorded, real or crashed', () => {
  for (const servers of [1, 3]) {
    const text = label(run({ sample: true, servers, real: true }))
    expect(text).toBe(`Made-up sample of ${servers} server${servers === 1 ? '' : 's'}. Not a run.`)
    expect(text).not.toMatch(/recorded|real|crashed/i)
  }
})

test('the headline speaks of machines only when there were several, and says "all" only for more than two servers', () => {
  expect(headline({ servers: 1, machine: one, real: false })).toBe('A virtax server crashes, and its machine goes on.')
  expect(headline({ servers: 1, machine: { n: 1, of: 2 }, real: false })).toBe('A virtax server crashes, and its machines go on.')
  expect(headline({ servers: 1, machine: one, real: true })).toBe('A real server crashes, and its machine goes on.')
  expect(headline({ servers: 2, machine: one, real: false })).toBe('Crash both servers. The work goes on.')
  expect(headline({ servers: 3, machine: one, real: false })).toBe('Crash all three servers. The work goes on.')
  expect([1, 3].map((servers) => crashOf({ servers, real: false }))).toEqual(['One virtual server crashes', 'Three virtual servers crash together'])
  expect(crashOf({ servers: 1, real: true })).toBe('One real server crashes')
  expect([1, 2].map((servers) => crashOf({ servers, among: 3, real: false }))).toEqual(['One of three virtual servers crashes', 'Two of three virtual servers crash together'])
})

test('the result is a count over all rounds, says how many rounds that were, and is never a time', () => {
  const [good, lost] = [{ went_on: counted(24), of: counted(24), rounds: counted(3) }, { went_on: counted(0), of: counted(24) }]
  expect(outcome({ machine: { n: 1, of: 8 }, ...good })).toBe('24 of 24 machines went on, in 3 runs.')
  expect(outcome({ machine: { n: 1, of: 8 }, went_on: counted(8), of: counted(8), rounds: counted(1) })).toBe('8 of 8 machines went on, in 1 run.')
  expect(outcome({ machine: one, went_on: counted(5), of: counted(5), rounds: counted(5) })).toBe('It went on 5 of 5 times.')
  // One that was lost is not hidden by the words.
  expect(outcome({ machine: { n: 1, of: 8 }, ...good, went_on: counted(23) })).toBe('23 of 24 machines went on, in 3 runs.')
  expect(alone({ version: 'vx 0.1.19', ...lost })).toBe('virtax v0.1.19 alone: 0 of 24.')
})

test('a second Linux that is seen only after the machine runs did not wake just then', () => {
  const event = (step: 'machine_runs' | 'second_linux', t_ms: number, server = 1) => ({ ...run({}).events[0]!, step, t_ms, server })
  const [early, runs, late] = [event('second_linux', 5), event('machine_runs', 10), event('second_linux', 20)]
  expect(says({ machine: one, events: [runs, late] }, late)).toBe('Second Linux seen')
  expect(says({ machine: one, events: [early, runs] }, early)).toBe('Second Linux woke')
  // The machine of another server says nothing about this one.
  expect(says({ machine: one, events: [event('machine_runs', 10, 2), late] }, late)).toBe('Second Linux woke')
  // When virtax was seen on a server is not when it began to run there.
  expect(says({ machine: one, events: [{ ...late, step: 'virtax_runs' }] }, { ...late, step: 'virtax_runs' })).toBe('virtax seen running')
  expect(wordOf({ machine: one }, 'machine_runs')).toBe('The machine runs again')
  expect(wordOf({ machine: { n: 1, of: 2 } }, 'machine_runs')).toBe('Machines run again')
})

test('the limits are read as words, not as marks', () => {
  const html = plainHtml('# Limits\n\nIn work.\n\n- See [its page](https://example.org/a#b) & `vx [x](https://e.org)`. <!-- not a result: a note -->\n- 1 < 2 <!-- never closed\n- **Strong words.** 2 ** 3')
  expect(html.split('\n')).toEqual([
    '<p>In work.</p>',
    '<ul>',
    '<li>See <a href="https://example.org/a#b">its page</a> &amp; <code>vx [x](https://e.org)</code>.</li>',
    '<li>1 &lt; 2 &lt;!-- never closed</li>',
    '<li><strong>Strong words.</strong> 2 ** 3</li>',
    '</ul>',
  ])
  expect(plainHtml('[a](javascript:b)')).toBe('<p>[a](javascript:b)</p>')
  // A link from docs/ to another file of the repository. On this page the same words would lead nowhere.
  const at = (path: string) => `https://example.org/at/${path}`
  expect(plainHtml('In [results/a](../results/a/README.md).', at)).toBe('<p>In <a href="https://example.org/at/../results/a/README.md">results/a</a>.</p>')
  expect(plainHtml('See [`a.md`](a.md#b) and `**c**`.', at)).toBe('<p>See <a href="https://example.org/at/a.md#b"><code>a.md</code></a> and <code>**c**</code>.</p>')
  // An item can go on in the next line, and have a list or a table of its own.
  expect(plainHtml('Net:\n- One\n  more.\n  - Its `own`.\n\n- Two:\n\n  | A | B |\n  |---|---|\n  | 1 | 2 |\n\nEnd\nhere.\n- Three').split('\n')).toEqual([
    '<p>Net:</p>', '<ul>', '<li>One more.', '<ul>', '<li>Its <code>own</code>.</li>', '</ul></li>',
    '<li>Two:', '<table>', '<thead><tr><th scope="col">A</th><th scope="col">B</th></tr></thead>', '<tbody>', '<tr><th scope="row">1</th><td data-head="B">2</td></tr>', '</tbody>', '</table></li>', '</ul>',
    '<p>End here.</p>', '<ul>', '<li>Three</li>', '</ul>',
  ])

  // The file of the repository has no form that this small reader does not know.
  const limits = plainHtml(readFileSync(new URL('../../docs/LIMITS.md', import.meta.url), 'utf8'), at)
  expect(limits).not.toMatch(/`|\]\(|&lt;!--|\*\*/)
  expect(limits).not.toMatch(/\| |<(p|li|td)>[-*] | - \*\*|<\/p>[^\n]/)
  expect(limits.match(/<li>/g)!.length).toBeGreaterThan(100)
  // Each cell stands under the name of its column.
  for (const [table] of limits.matchAll(/<table>[^]*?<\/table>/g)) expect(table).not.toContain('undefined')
})
