# virtax v0.1.24 alone, with a crash: what is fixed before the first round

State: written on 27 December 2026, 23:46 UTC, before any round of it. Nothing below has a result yet.

## Why

My build is made from virtax v0.1.19, and the comparison in README.md is with v0.1.19 as its makers publish it. The same crash was played with v0.1.21 on 25 December ([the page](../github-plain-0.1.21/README.md)). On 27 December 2026 they published v0.1.24. So: when the Linux of a server panics, does a machine of v0.1.24 go on, or is it still lost?

## What is played

- `./try plain --yes`, the same half with virtax alone that the comparison comes from: the same virtual server, machine, caller, crash and judge. The server gets 4 GiB of memory and nothing of mine.
- One file is another one: `tests/qemu/virtax.txt` names v0.1.24 and the SHA-256 of its `SHA256SUMS`, 191998ac5dfb77721834c69c23857039eb38af7bbb344ee7900270e0cacafce0. That sum is the same at the place from which `./try` loads and on the release page on GitHub, and the list in it names every other file that is loaded. This change is one commit, and only on the branch that starts the rounds, since my build stays on v0.1.19.
- `.github/workflows/newest.yml` starts it, as it is on main. Each job is one new computer and plays one round at most. A run has 8 computers, four at a time.
- At least 3 judged rounds. If fewer than 3 were judged after a run, there is one more run of 8, and after 3 runs it ends with what it has. So it ends by the number of judged rounds or of runs, and never by what the verdicts say. All rounds of a run count, also those after the third judged one.

## Which computers

GitHub gives each job a computer by lot, and its processor is read before the round.

- AMD, each model: played and counted. The rounds with my build on such computers (`results/github-ours`) are all on processors by AMD, so these are too.
- Any other: not played, and listed as not played.

## What counts

The judge is the one of every round, `./try check`, and nothing in it is changed for this. For each round it says what became of the open connection, of the machine (by its boot id) and of a value that was only in its memory.

- **Lost everything:** the connection was reset or fell silent, the machine started anew, and the value is gone. A round in which the new machine answered and fell silent later is one of these too, and the page says it beside the round, in the judge's own word. The plan for v0.1.21 did not name that case, and one round of it was like that.
- **Not everything was lost:** any other judged round with a crash. If there is one, it says so here and wherever the result is told.
- **No verdict:** INCOMPLETE, INVALID, or a job that GitHub ended.

No round is played again and none is left out: README.md here gets a line for every computer of every run, with its processor. If the workflow has to be changed after a run, this page says what was changed and why, and the rounds before that stay in the list. If `./try` cannot install v0.1.24 as it is, that is said here too, with what it printed.

The raw files of each round, and what `./try` printed, are kept here.

## What I expect

Every judged round lost everything, as with v0.1.19 and v0.1.21. The notes of v0.1.22, v0.1.23 and v0.1.24 name nothing that keeps a machine over a panic of its server. One thing can look different: by the notes of v0.1.22 a server no longer answers with a reset from its boot on. So the open connection may fall silent where it was reset before. Both count as lost.

## What this cannot say

It is about one kind of crash, a panic of the server's Linux, with one machine whose memory is all it has. It says nothing about my build on v0.1.24, which was not made. The servers are virtual computers inside virtual computers, so no time from here is a measurement of virtax.
