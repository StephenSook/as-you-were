# virtax v0.1.21 alone, with a crash: what is fixed before the first round

State: written on 25 December 2026, 14:49 UTC, before any round of it. Nothing below has a result yet.

## Why

Our build is made from virtax v0.1.19, and the comparison in README.md is with v0.1.19 as its makers publish it. Since then they have published v0.1.21, on 25 December 2026. So: when the Linux of a server panics, does a machine of v0.1.21 go on, or is it still lost?

## What is played

- `./try plain --yes`, the same half with virtax alone that the comparison comes from: the same virtual server, machine, caller, crash and judge. The server gets 4 GiB of memory and nothing of ours.
- One file is another one: `tests/qemu/virtax.txt` names v0.1.21 and the SHA-256 of its `SHA256SUMS`, f1445eb6f4750fc387ff9350d5cee3960b3607bc5025b120f92764287325e4ec. That sum is the same at the place from which `./try` loads and on the release page on GitHub, and the list in it names every other file that is loaded. This change is one commit, and only on the branch that starts the rounds, since our build stays on v0.1.19.
- `.github/workflows/newest.yml` starts it. Each job is one new computer and plays one round at most. A run has 8 computers, four at a time.
- At least 3 judged rounds. If fewer than 3 were judged after a run, there is one more run of 8, and after 3 runs it ends with what it has. So it ends by the number of judged rounds or of runs, and never by what the verdicts say. All rounds of a run count, also those after the third judged one.

## Which computers

GitHub gives each job a computer by lot, and its processor is read before the round.

- AMD, each model: played and counted. The rounds with our build on such computers (`results/github-ours`) are all on processors by AMD, so these are too.
- Any other: not played, and listed as not played.

## What counts

The judge is the one of every round, `./try check`, and nothing in it is changed for this. For each round it says what became of the open connection, of the machine (by its boot id) and of a value that was only in its memory.

- **Lost everything:** the connection was reset or fell silent, the machine started anew, and the value is gone.
- **Not everything was lost:** any other judged round with a crash. If there is one, it says so here and wherever the result is told.
- **No verdict:** INCOMPLETE, INVALID, or a job that GitHub ended.

No round is played again and none is left out: README.md here gets a line for every computer of every run, with its processor. If the workflow has to be changed after a run, this page says what was changed and why, and the rounds before that stay in the list.

The raw files of each round, and what `./try` printed, are kept here.

## What we expect

Every judged round lost everything, as with v0.1.19. The notes of the releases since then name nothing that keeps a machine over a panic of its server.

## What this cannot say

It is about one kind of crash, a panic of the server's Linux, with one machine whose memory is all it has. It says nothing about our build on v0.1.21, which was not made. The servers are virtual computers inside virtual computers, so no time from here is a measurement of virtax.
