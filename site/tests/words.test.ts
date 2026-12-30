// The words of the first screen that depend on what kind of run it shows.
import { readFileSync } from 'node:fs'
import { expect, test } from '@playwright/test'
import type { Counted, Long, Run } from '../src/data/run.ts'
import { plainHtml } from '../src/evidence/page.ts'
import { kernelLimit, kernelsIn } from '../src/data/kernels.ts'
import { alone, alsoHtml, crashOf, headline, hundredHtml, intro, kernelHtml, kernelNote, label, labelHtml, otherHtml, outcome, pressHtml, says, waits, whose, wordOf } from '../src/stage/render.ts'

const run = (parts: Partial<Run>): Run => ({
  date_utc: '2026-12-20', servers: 3, real: false, cpu: 'AMD EPYC Processor', machine: { n: 1, of: 8 }, sample: false, samples: [] as Run['samples'], version: 'vx 0.1.19+ayw.0123456789ab',
  events: [{ t_ms: 1, server: 1, step: 'panic', count: null, text: '', file: 'f', line: 1, kind: 'planted crash' }],
  ...parts,
} as Run)
const one = { n: 1, of: 1 }
const counted = (value: number) => ({ value }) as Counted

test('the second button says what the run is that it opens, whichever run comes first, and has no count', () => {
  const [first, real] = [run({ id: 'first' } as Partial<Run>), run({ id: 'real', real: true, servers: 1, machine: one } as Partial<Run>)]
  const ways = (...runs: Run[]): string[][] => [...otherHtml(runs).matchAll(/<a class="([^"]*)" href="([^"]*)"[^>]*>(.*?)<\/a>/g)].map(([, kind, href, said]) => [kind!, href!, said!.replace(/<[^>]*>/g, '')])
  expect(ways(first, real)).toEqual([
    ['to-real', 'evidence/#real', 'A crash of the real server, recorded'],
    ['to-virtual', './', 'A crash of three virtual servers, recorded'],
  ])
  expect(ways(real, first)).toEqual([
    ['to-real', './', 'A crash of the real server, recorded'],
    ['to-virtual', 'evidence/#first', 'A crash of three virtual servers, recorded'],
  ])
  expect(ways({ ...first, servers: 1 }, real)[1]![2]).toBe('A crash of one virtual server, recorded')
  // A made-up run was not recorded.
  expect(ways({ ...first, sample: true }, { ...real, sample: true }).map(([, , said]) => said)).toEqual(['A crash of the real server', 'A crash of three virtual servers'])
  // Without a run of the other kind there is no second button.
  expect([[], [first], [first, first], [real]].map((runs) => otherHtml(runs))).toEqual(['', '', '', ''])
})

test('across from the name stands the count of the long series, and on a small screen the same in two lines', () => {
  const long = { id: 'l', real: true, went_on: counted(4), of: counted(5), loads: { each: [{}, {}, {}] } } as Long
  for (const [html, rows] of [[alsoHtml(long), 4], [hundredHtml(long), 2]] as const) {
    expect(html).toContain('<a href="evidence/#l" data-tally="l">')
    expect(html.match(/<span>/g)).toHaveLength(rows)
    // One that was lost is not hidden by the words.
    expect(html.replace(/<[^>]*>/g, '')).toBe('4 of 5 crashes of a real server: the machine went on, under three loads')
  }
})

test('over the button stands who counts, and that the second Linux is in the server that crashed', () => {
  const said = (parts: Partial<Run>): string => intro(run(parts)).replace(/<[^>]*>/g, '')
  const number = 'The number: answers of one virtual machine, counted by a caller. '
  expect(said({})).toBe(`${number}If a server's Linux panics, a second Linux in that server takes over. Its machines keep their memory.`)
  expect(said({ servers: 1, machine: one })).toBe(`${number}If the server's Linux panics, a second Linux in that server takes over. The machine keeps its memory.`)
  // The judges looked at one of several, and the number is of that one. The first page says so, and the page of proof too.
  const of = (machines: number): string => `The number: answers of one of its ${machines === 3 ? 'three' : machines} machines, counted by a caller. If its Linux panics, a second Linux in the server takes over. The machines keep their memory.`
  for (const value of [3, 12]) expect(said({ servers: 1, machine: one, on_server: { value } as Run['on_server'] })).toBe(of(value))
  expect(said({ servers: 1, machine: { n: 1, of: 3 } })).toBe(of(3))
  expect(said({ servers: 1, machine: one, on_server: { value: 1 } as Run['on_server'] })).toBe(said({ servers: 1, machine: one }))
})

test('on which builds of the kernel machines are protected is read in the source, and a list of another form stops the build', () => {
  const file = readFileSync(new URL('../../raise/state/src/kernels.rs', import.meta.url), 'utf8')
  const now = kernelsIn(file)
  for (const { release, ubuntu, line } of now) {
    expect(file.split('\n')[line - 1]).toContain(`"${release}"`)
    const above = file.split('\n').slice(line - 3, line - 1).filter((one) => one.trim() !== '[').at(-1)
    expect(above).toContain(`Ubuntu ${ubuntu}, linux-image-${release}.`)
  }
  const said = (...releases: string[]): string => kernelHtml(releases.map((release, line) => ({ release, ubuntu: '24.04', line }))).replace(/<[^>]*>/g, '')
  const always = 'No custom kernel: the server keeps its Ubuntu kernel, and the second Linux starts from that same kernel file. '
  expect(said('7.0.0-56-generic')).toBe(`${always}So far machines are protected on one kernel build only, 7.0.0-56-generic of Ubuntu 24.04.`)
  // The first page has room for one name. Of several it says how many, and the page behind the link names each.
  const two = ['7.0.0-56-generic', '6.8.0-90-generic'].map((release, line) => ({ release, ubuntu: '24.04', line }))
  expect(said(...two.map(({ release }) => release))).toBe(`${always}So far machines are protected on two kernel builds only.`)
  expect(kernelLimit(two)).toBe('So far machines are protected on two kernel builds only: 7.0.0-56-generic of Ubuntu 24.04, 6.8.0-90-generic of Ubuntu 24.04.')
  for (const html of [kernelHtml(now), kernelNote]) expect(html).toContain('<a href="evidence/#limits">')
  // The one line of a small screen begins as the wide one does.
  expect(always).toContain(kernelNote.replace(/<[^>]*>/g, '').slice(0, -1))
  // One more build in the list, as rustfmt sets two of them. What stands behind the list does not count.
  const id = '"0123456789abcdef0123456789abcdef01234567",'
  const list = (...releases: string[]): string => `const TRIED: &[[&str; 4]] = &[\n${releases.map((one) => `    [\n        // Ubuntu 24.04, linux-image-${one}.\n        "${one}",\n        ${id}\n        ${id}\n        ${id}\n    ],\n`).join('')}];\n\nlet other = "7.0.0-57-generic";\n`
  expect(kernelsIn(list('7.0.0-56-generic', '6.8.0-90-generic'))).toEqual([{ release: '7.0.0-56-generic', ubuntu: '24.04', line: 4 }, { release: '6.8.0-90-generic', ubuntu: '24.04', line: 11 }])
  // The same with the comment above the bracket, as this list has it since it holds more than one build. A line more between them is another form.
  const outside = (between = ''): string => list('7.0.0-56-generic', '6.17.0-42-generic').replace(/    \[\n        (\/\/ .*\n)/g, `    $1${between}    [\n`)
  expect(kernelsIn(outside())).toEqual([{ release: '7.0.0-56-generic', ubuntu: '24.04', line: 4 }, { release: '6.17.0-42-generic', ubuntu: '24.04', line: 11 }])
  expect(() => kernelsIn(outside('\n'))).toThrow(/kernels\.rs/)
  for (const other of ['', list(), list('7.0.0-56-generic', '7.0.0-56-generic'), list('7.0.0-56-generic').replace('TRIED', 'KNOWN'), list('7.0.0-56-generic').replace('image-7', 'image-8')]) expect(() => kernelsIn(other)).toThrow(/kernels\.rs/)
})

test('a recorded run says when it was, on what, and that the crash was on purpose', () => {
  expect(label(run({}))).toBe('Recorded run, 20 December 2026, 3 virtual servers on AMD. I crashed them on purpose. Shown: first counted run of build 0123456789ab, machine 1.')
  expect(label(run({ servers: 1, real: true, cpu: 'Intel(R) Xeon(R)', machine: one }))).toBe('Recorded run, 20 December 2026, 1 real server on Intel. I crashed it on purpose. Shown: the first counted run of build 0123456789ab.')
  const caller = { text: 'in the same data centre', path: 'results/x/README.md', line: 9, kept: 'c' }
  expect(label(run({ servers: 1, real: true, machine: one, caller }))).toBe('Recorded run, 20 December 2026, 1 real server on AMD. I crashed it on purpose. The caller was another server in the same data centre. Shown: the first counted run of build 0123456789ab.')
  // A build from before the one that is handed in is not shown without saying so.
  expect(label(run({ earlier: true }))).toMatch(/ Shown: first counted run of an earlier build, 0123456789ab, machine 1\.$/)
  // The plan of the round on virtax alone says that only the build is another one there, so the caller is the same.
  const plain = { cpu: run({}).cpu, date_utc: '2026-12-20', same: { text: 'on the server only the build is another one' } } as Run['plain']
  expect(label(run({ servers: 1, real: true, machine: one, caller, plain }))).toContain(' The caller, another server in the same data centre, measured both: my change and virtax alone. ')
  const phone = labelHtml(run({ servers: 1, real: true, machine: one, caller, plain }), 'https://github.com/one/two').replace(/<span class="(spare|far)">[^<]*<\/span>/g, '').replace(/<[^>]*>/g, '')
  expect(phone).toBe('Recorded 20 December, 1 real server. The caller, another server, measured both. Shown: the first counted run of build 0123456789ab.')
  // Where virtax alone ran on another computer, the first screen says so, and when.
  const elsewhere = { cpu: 'AMD EPYC 2', date_utc: '2026-12-19T23:00:00Z' } as Run['plain']
  expect(label(run({ plain: elsewhere }))).toContain(' I crashed them on purpose. virtax alone ran on 19 December, on another computer. Shown: ')
  expect(label(run({ plain: { ...elsewhere, cpu: run({}).cpu } }))).toContain(' virtax alone ran on 19 December. Shown: ')
  // A processor that does not say its maker is not given one.
  expect(label(run({ cpu: 'QEMU Virtual CPU' }))).toContain('3 virtual servers. ')
})

test('once the run is played, the line says which answer came after the silence, whose it was and of which build, and how long the silence was', () => {
  const panic = { ...run({}).events[0]!, t_ms: 70 }
  // The machine that is shown need not be on the first server.
  const events = [panic, { ...panic, t_ms: 1990, server: 3, step: 'machine_runs', machine: 3 }, { ...panic, t_ms: 2000, server: 2, step: 'machine_runs', machine: 1 }]
  const data = { pause_ms: 1938, silences: [[62, 2000]], samples: [[1, 1070], [62, 1071], [2000, 1072]], events } as unknown as Partial<Run>
  expect(waits(run(data))).toBe('Waiting for answer 1,072')
  expect(whose(run(data))).toBe('First counted run of build 0123456789ab, machine 1, on Server 2: answer 1,072 after 1,938 ms.')
  expect(whose(run({ ...data, events: [panic] }))).toBe('First counted run of build 0123456789ab, machine 1: answer 1,072 after 1,938 ms.')
  expect(whose(run({ ...data, machine: one }))).toBe('First counted run of build 0123456789ab: answer 1,072 after 1,938 ms.')
  expect(label(run(data), whose(run(data)))).toMatch(/^Recorded run, .* First counted run of build 0123456789ab, machine 1, on Server 2: answer 1,072 after 1,938 ms\.$/)
  // The made-up sample says of itself only that it is one.
  expect(label(run({ ...data, sample: true }), whose(run(data)))).toBe('Made-up sample of 3 servers. Not a run.')
})

test('for three servers it says that a fourth one stays up', () => {
  const storage = { text: 'fourth server, with the pool, stays up', path: 'docs/CLUSTER-TEST.md', line: 9, kept: 'c' }
  expect(label(run({ storage }))).toBe('Recorded run, 20 December 2026, 3 virtual servers on AMD. I crashed them on purpose. A fourth, with the shared storage, stays up. Shown: first counted run of build 0123456789ab, machine 1.')
  // A phone leaves out what the style sheet hides, and it still says that this is a recording, of when, and of what.
  const phone = labelHtml(run({ storage }), 'https://github.com/one/two').replace(/<span class="spare">[^<]*<\/span>/g, '').replace(/<[^>]*>/g, '')
  expect(phone).toBe('Recorded 20 December, 3 virtual servers. A fourth stays up. Shown: first counted run of build 0123456789ab, machine 1.')
  expect(label(run({ storage, sample: true }))).toBe('Made-up sample of 3 servers. Not a run.')
})

test('the button says that it plays a recording at its real speed, and on the made-up sample it does not', () => {
  const said = (parts: Partial<Run>): string => pressHtml(run(parts)).replace(/<[^>]*>/g, '')
  expect(said({})).toBe('Crash all three Recorded, at real speed')
  expect(said({ servers: 1 })).toBe('Crash it Recorded, at real speed')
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
  const [none, three] = [null, { value: 3 } as Run['on_server']]
  expect(headline({ servers: 1, machine: one, on_server: none, real: false })).toBe('A virtax server crashes, and its machine goes on.')
  expect(headline({ servers: 1, machine: { n: 1, of: 2 }, on_server: none, real: false })).toBe('A virtax server crashes, and its machines go on.')
  expect(headline({ servers: 1, machine: one, on_server: three, real: true })).toBe('A real server crashes, and its machines go on.')
  expect(headline({ servers: 1, machine: one, on_server: none, real: true })).toBe('A real server crashes, and its machine goes on.')
  expect(headline({ servers: 2, machine: one, on_server: none, real: false })).toBe('Crash both servers. The work goes on.')
  expect(headline({ servers: 3, machine: one, on_server: none, real: false })).toBe('Crash all three servers. The work goes on.')
  expect([1, 3].map((servers) => crashOf({ servers, real: false }))).toEqual(['One virtual server crashes', 'Three virtual servers crash together'])
  expect(crashOf({ servers: 1, real: true })).toBe('One real server crashes')
  expect([1, 2].map((servers) => crashOf({ servers, among: 3, real: false }))).toEqual(['One of three virtual servers crashes', 'Two of three virtual servers crash together'])
})

test('the result is a count over all rounds, says how many rounds that were, and is never a time', () => {
  const [good, lost] = [{ went_on: counted(24), of: counted(24), rounds: counted(3), servers: 3, on_server: null }, { went_on: counted(0), of: counted(24) }]
  expect(outcome({ machine: { n: 1, of: 8 }, ...good })).toBe('24 of 24 machines went on, in 3 runs.')
  expect(outcome({ machine: { n: 1, of: 8 }, ...good, went_on: counted(8), of: counted(8), rounds: counted(1) })).toBe('8 of 8 machines went on, in 1 run.')
  const single = { servers: 1, machine: one, went_on: counted(5), of: counted(5), rounds: counted(5) }
  // One machine of each crash was judged there, so the crashes are counted.
  expect(outcome(single)).toBe('The work went on in 5 of 5 crashes.')
  expect(outcome({ ...single, ...{ went_on: counted(0), of: counted(1) } })).toBe('The work went on in 0 of 1 crash.')
  // Of a build from before the one that is handed in the result says so itself.
  expect(outcome({ ...single, earlier: true })).toBe('An earlier build: 5 of 5 went on.')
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
