# `./try` on a public computer of GitHub, both halves

On 31 December 2026 I started the workflow `try` by hand on this repository, not in a fork: <https://github.com/StephenSook/as-you-were/actions/runs/52880081522>, job `try (1)`, commit fead4a5fc5fd1b25ac151ae6fe4ef6c1b36f50f2. GitHub gave it a computer with an AMD EPYC 9V45, so both halves ran: virtax v0.1.19 alone, and the build that I hand in, 969a6ec05115, as it is published. <!-- not a result: the run, its commit and its processor, from meta.json and report.txt here -->

One crash for each half. With virtax alone the machine lost everything. With my build it went on, on the same connection.

| | virtax v0.1.19 alone | The build that I hand in |
| --- | --- | --- |
| What the judge says | lost everything | carried on |
| The caller's open connection | reset | kept |
| The start of the machine, and the value in its memory | another one, gone | the same, kept |
| Answers on that connection before the order to crash | 117 | 226 |
| After it | 8, until the server's Linux had stopped | 198, each question counted once |
| The longest silence on it | | 2.8 s |
| A new connection was answered | 37.4 s after the order | 7.1 s after the order |
| Minutes that it took, as `./try` printed them | 5:07 | 4:16 |

<!-- not a result: one round for each half, from plain.log, ours.log and try.cast here, held by tests/rounds/test_judge.py -->

## What it does not say

- It is one round for each half. No table of this repository counts it, and it says nothing about how often a machine goes on.
- The caller stopped asking on its old connection a good 16 s after the order. A connection that falls silent later would not have shown. <!-- not a result: from ours/caller.jsonl and ours/meta.json here -->
- The server was a virtual computer inside a virtual one, and its machine one more inside that. So no time here is a measurement of virtax or of my build.
- A run that I started the same way on 30 December got a processor by Intel and played the half with virtax alone: <https://github.com/StephenSook/as-you-were/actions/runs/52852826052>. Its files are not here. <!-- not a result: what a log of GitHub says -->

## The files

They are those of the run's artifact `try`, which GitHub keeps until 14 January 2027. Only the names are others.

| Here | What it is |
| --- | --- |
| `plain/` and `ours/` | the raw files of the two rounds. There they are `try-20261231T013835Z` and `ours-20261231T014343Z` |
| `plain.log` and `ours.log` | what `./try` wrote down of each half |
| `try.cast` | all that it printed, with the time of each piece, for asciinema |
| `refused.txt` | what `./try check` said to a copy of each round with one answer taken out. It is from the log of the job |

Count them again, on any computer with Python: `./try check results/github-both-halves/plain results/github-both-halves/ours`. It ends with 0.
