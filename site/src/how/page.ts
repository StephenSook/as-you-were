// The page that says how it works, as HTML text written by the build: the drawing of the repository, and under it the crash of the first
// page, step by step. Each time comes from the round, and each step leads to its code.
import { escape, lineOf } from '../data/link.ts'
import type { Recovery, Run } from '../data/run.ts'
import { panicOf } from '../data/window.ts'
import { buildOf, mark, mine, shown, span, words as counts } from '../stage/render.ts'
import { words } from '../stage/recovery.ts'

export const drawing = { wide: 'how.svg', narrow: 'how-narrow.svg' }

// A function of the repository: its file, and the words with which it begins there. The build looks for them, so no link leads to a line
// from which the function has gone.
export type Code = { file: string; name: string; begins: string }
type Step = Recovery['step']

export const code: Record<Step, Code[]> = {
  stop: [
    { file: 'virtax/worker/kernel/c/still.c', name: 'virtax_still_ask', begins: 'static void notrace virtax_still_ask(' },
    { file: 'virtax/worker/kernel/c/crash.c', name: 'virtax_crash_save', begins: 'void notrace virtax_crash_save(' },
  ],
  linux: [
    { file: 'virtax/worker/kernel/c/crash.c', name: 'virtax_crash_all', begins: 'static void notrace virtax_crash_all(' },
    { file: 'raise/first/src/main.rs', name: 'begin', begins: 'fn begin(' },
  ],
  told: [
    { file: 'raise/first/src/main.rs', name: 'same_module', begins: 'fn same_module(' },
    { file: 'raise/next/src/main.rs', name: 'next', begins: 'fn next(' },
  ],
  drives: [{ file: 'raise/next/src/main.rs', name: 'go_over', begins: 'fn go_over(' }],
  storage: [
    { file: 'raise/next/src/programs.rs', name: 'storage', begins: 'pub fn storage(' },
    { file: 'virtax/worker/storage/src/vhost/inflight.rs', name: 'recover', begins: 'pub fn recover(' },
  ],
  network: [
    { file: 'raise/net/src/taps.rs', name: 'silence', begins: 'fn silence(' },
    { file: 'raise/net/src/taps.rs', name: 'put', begins: 'pub fn put(' },
    { file: 'raise/net/src/flows.rs', name: 'find', begins: 'pub fn find<' },
  ],
  goes: [{ file: 'raise/next/src/machines.rs', name: 'bring', begins: 'async fn bring(' }],
  answer: [],
}

// What happens in each step. Each sentence is one of the code that stands beside it.
const does: Record<Step, (run: Run) => string> = {
  stop: () => 'The processor that crashed saves what it holds of a machine and tells the others to stop. Each of them saves its own.',
  linux: () => 'One processor copies what KVM knows of the machines into the memory that is kept, and jumps into the second Linux. Its first program silences the cards. Then it sees that every processor has stopped.',
  told: ({ on_server }) => `It checks the server and finds the kept memory again. virtax's worker gets a note for each of the ${counts[on_server!.value] ?? shown(on_server!.value)} machines, so it starts none of them from its disk.`,
  drives: () => "The server's own drives are mounted, and the second Linux goes over to them.",
  storage: () => "virtax's storage server starts again. It takes up the disk requests that were open.",
  network: () => 'The way to the caller is built again. This began beside the drives, so only its end shows here. Until it is whole the server sends the callers no reset, which would end their connections.',
  goes: () => 'A new monitor takes the machine over, with the memory that it had. It runs on from where it stood.',
  answer: () => 'The machine still has its side of the connection, so TCP sends again what had no answer.',
}

export type How = {
  run: Run
  repo: string
  // The line of kept.txt that says when a step was done. A made-up round has none.
  lines: Partial<Record<Step, number>> | null
  // What the drawing says to who does not see it, in its own words.
  alt: string
  // Where a function of the repository begins, and where a page of it is, at the commit that holds the file as it is here.
  at(code: Code): string
  page(path: string): string
}

function stepsHtml({ run, repo, lines, at, page }: How): string {
  const parts = run.recovery
  if (!parts || !lines) return ''
  const [from, to] = run.silences.find(([a, b]) => b - a === run.pause_ms)!
  const { before, after } = span(run)
  const lineAt = (count: number): number => run.sample_lines[run.samples.findIndex(([, n]) => n === count)]!
  const answer = (count: number): string => `<a href="${lineOf(repo, run, run.answers, lineAt(count))}">${shown(count)}</a>`
  const panic = run.events.find((e) => e.step === 'panic')!
  const share = (ms: number): string => `${(((ms - from) / (to - from)) * 100).toFixed(2)}%`
  const row = ({ step, min_ms, max_ms, end_ms }: Recovery, i: number): string => {
    const begin = i === 0 ? from : parts[i - 1]!.end_ms
    const line = lines[step]
    const links = [
      ...code[step].map((one) => `<a href="${escape(at(one))}"><code>${one.file.split('/').at(-1)}</code> ${one.name}</a>`),
      ...(step === 'answer' ? [`<a href="${escape(page('docs/DESIGN.md#why-does-the-callers-tcp-connection-survive'))}">Why the connection survives</a>`] : []),
    ]
    return `<li data-step="${step}" style="--from:${share(begin)};--to:${share(end_ms)}">
<h3>${words[step]}</h3>
<p class="ms">${shown(min_ms)}${min_ms === max_ms ? '' : ` to ${shown(max_ms)}`} ms</p>
<i class="bar" aria-hidden="true"></i>
<p class="does">${does[step](run)}</p>
<p class="ways">${links.join(' ')}${line ? ` <a class="raw" href="${lineOf(repo, run, 'kept.txt', line)}">kept.txt:${line}</a>` : ''}</p>
</li>`
  }
  return `<section id="steps" data-run="${escape(run.id)}">
<h2>${shown(run.pause_ms)} ms, step by step</h2>
<p>This is the crash that the first page plays, with ${run.earlier ? mine(run) : `my ${buildOf(run)}`}. <a href="../">Play it</a></p>
<div class="edge crash">
<p>The Linux of the server panics. I ordered it.</p>
<p><a href="${lineOf(repo, run, panic.file, panic.line)}"><code>${escape(panic.text)}</code></a></p>
<p>${from > panicOf(run) ? `The machine still gives answer ${answer(before)}. Then` : `The last answer is ${answer(before)}, and`} the caller hears nothing.</p>
</div>
<ol class="steps">
${parts.map(row).join('\n')}
</ol>
<div class="edge back">
<p>Answer ${answer(after)} comes on the same connection, ${shown(run.pause_ms)} ms after the last one.</p>
</div>
<p class="clocks">Two clocks: the server timed the steps from the word to stop on, and the caller timed the silence. What is left over lies before that word or after the machine went on, so the first time and the last one are ranges.</p>
</section>`
}

export function howHtml(how: How): string {
  const { run, repo, page } = how
  const narrow = '(max-width: 640px)'
  return `<main class="evidence how"${run.sample ? ' data-sample' : ''}>
${run.sample ? '<p class="sample-flag">Sample data. Not a run.</p>' : ''}
<header>
<p class="name"><a href="../">${mark}As You Were</a></p>
<nav aria-label="Other pages">
<a href="../evidence/">The proof</a>
<a href="../count/">Count a test on virtual servers</a>
<a href="${escape(repo)}">Code</a>
</nav>
</header>
<h1>How it works</h1>
<p class="lead">A second Linux sleeps in the server's own memory. When the first one crashes, the second takes the machines over where they stand.</p>
<figure class="drawn">
<picture>
<source media="${narrow}" srcset="../pictures/${drawing.narrow}">
<img src="../pictures/${drawing.wide}" width="1600" height="1000" alt="${how.alt}">
</picture>
</figure>
${stepsHtml(how)}
<section>
<h2>What was hard</h2>
<p><a href="${escape(page('docs/DESIGN.md#the-hard-parts'))}">Each hard part, with its code and its test</a></p>
<p><a href="${escape(page('docs/DESIGN.md#the-bad-moments'))}">What happens when the crash comes at a bad moment</a></p>
<p><a href="${escape(page('docs/ONE-WRITE.md'))}">One write to a disk, across the panic</a></p>
<p><a href="../evidence/#limits">What it cannot do</a></p>
</section>
</main>`
}
