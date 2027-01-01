# virtax v0.1.30 alone, with a crash: what is fixed before the first round

State: written on 1 January 2027, 06:00 UTC, before any round of it. Nothing below has a result yet.

## Why

My build is made from virtax v0.1.19. The newest release that I crashed alone until now is v0.1.29, on GitHub's public computers ([the page](../github-plain-0.1.29/README.md)). On 1 January 2027, at 05:47 UTC, virtax's makers published v0.1.30. So I ask the same of it: when the Linux of a server panics, does a machine of v0.1.30 go on, or is it still lost?

## What is played

The same as with v0.1.29, by [its plan](../github-plain-0.1.29/PLAN.md):

- `./try plain --yes`, the half with virtax alone of the round that `./try` plays: the same virtual server, machine, caller, crash and judge. The server gets 4 GiB of memory and nothing of mine.
- One file is another one: `tests/qemu/virtax.txt` names v0.1.30 and the SHA-256 of its `SHA256SUMS`, 384443728e2633dd03492e2f8ed396fee6a4a1c5c9f881cd789e6b1cbab67c8a. That sum is the same at the place from which `./try` loads and on the release page on GitHub, and the list in it names every other file that is loaded. This change is one commit, and only on the branch that starts the rounds, `newest/v0.1.30`, since my build stays on v0.1.19.
- `.github/workflows/newest.yml` starts it, as it is on main. Each job is one new computer and plays one round at most. A run has 8 computers, four at a time.
- At least 3 judged rounds. If fewer than 3 were judged after a run, there is one more run of 8, and after 3 runs it ends with what it has. So it ends by the number of judged rounds or of runs, and never by what the verdicts say. All rounds of a run count, also those after the third judged one.

## Which computers

GitHub gives each job a computer by lot, and its processor is read before the round.

- AMD, each model: played and counted.
- Any other: not played, and listed as not played.

## What counts

The judge is the one of every round, `./try check`, and nothing in it is changed for this. For each round it says what became of the open connection, of the machine (by its boot id) and of a value that was only in its memory.

- **Lost everything:** the connection was reset or fell silent, the machine started anew, and the value is gone. A round in which the new machine answered and fell silent later is one of these too, and the page says it beside the round, in the judge's own word.
- **Not everything was lost:** any other judged round with a crash. If there is one, it says so here and wherever the result is told.
- **No verdict:** INCOMPLETE, INVALID, or a job that GitHub ended.

No round is played again and none is left out: README.md here gets a line for every computer of every run, with its processor. If the workflow has to be changed after a run, this page says what was changed and why, and the rounds before that stay in the list. If `./try` cannot install v0.1.30 as it is, that is said here too, with what it printed.

GitHub may show a run as red although every machine was lost. `./try` ends with 1 when the new machine falls silent later, and with 2 when a round has no verdict, and the workflow passes that on. The verdicts count here, and not the colour.

The raw files of each round, and what `./try` printed, are kept here.

## What I expect

Every judged round loses everything, as with the releases before it. The notes of v0.1.30 name nothing that keeps a machine over a panic of its server's Linux.

## What this cannot say

It is about one kind of crash, a panic of the server's Linux, with one machine whose memory is all it has. It says nothing about my build on v0.1.30, which was not made. The servers are virtual computers inside virtual computers, so no time from here is a measurement of virtax.
