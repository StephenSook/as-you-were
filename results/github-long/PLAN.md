# A longer look on GitHub's public computers: what is fixed before its first round

State: written on 25 December 2026, before any round of it. Nothing below has a result yet.

## Why

In `results/github-ours` 22 crashes on such computers were judged, and one is LOST: its first caller, the one from before the crash, got its last answer 19.7 s after the crash. In 20 of the 21 others that caller was asked for a shorter time than that, so the same loss would not have shown there. Here it is asked for at least 600 s after the crash.

## What is played

- The build of the release, from a run of `.github/workflows/try.yml` started by hand on the branch `try/release`: `ask` is 600. Each job is one new computer and plays one round, `./try ours --yes --ask 600`. The control with virtax alone is not played here.
- 110 computers, ten at a time. If fewer than 60 crashes were judged by then, 30 computers more, and again until 60 were. A computer with an Intel processor is one of these computers too, though it plays nothing.
- After 200 computers it ends with what it has. So it ends by the number of judged crashes or by the number of computers, and never by what the verdicts say. All rounds of all computers count, also those after the sixtieth judged crash.
- One computer before that, as a trial of the workflow. It shows whether the workflow does what is written here, and it is listed as the trial and never counted, whatever comes out. If the workflow or a program of the round is changed because of it, this page says what was changed and why, and there is one more trial. The count begins after a trial that needed no change, and from then on nothing is changed.

## Which computers

GitHub gives each job a computer by lot, and its processor is read before the round.

- Intel: not played. Our build keeps no machine there (docs/LIMITS.md). Listed as not played.
- AMD EPYC 9V45 and 9V74: played.
- AMD EPYC 7763: played too, and counted with the others, though the daily run of `./try` leaves it out. The lost round was on one. Of the 10 rounds with our build on it so far, 3 had no machine that answered within 900 s, and in 2 the machine fell silent before a crash was ordered. Its machine gets 900 s to start here as well. The result is given for all processors together and for each one by itself.
- Any other AMD processor on which our installer agrees to run: played and counted.

## What counts

The judge is the one of every round, `./try check`, and nothing in it is changed for this. `tests/rounds/how_long.py 600 <folder>...` counts the rounds from their files, all together and by processor, and can only be stricter.

- **Went on:** `./try check` says CARRIED ON, the first caller got an answer 600 s or more after the crash, and it never waited 120 s or longer for one.
- **Lost:** a crash was planted and judged, and it is none of the other three. Also HALF DEAF, SILENT, WAS SILENT and STARTED ANEW.
- **Silent without a crash:** the machine fell silent before the crash was ordered. That is no crash, so it is not among the judged ones. It is a fault all the same and gets its own number beside them, wherever the result is told.
- **No verdict:** INCOMPLETE, INVALID, no machine in time, or a job that GitHub ended. Also a round whose first caller was told to stop before 600 s while it still got its answers: it is listed with the time for which it was asked. A connection that broke or fell silent before that is lost and not one of these.

Judged crashes are those that went on and those that were lost.

## The list

No round is played again and none is left out. The list has a line for every computer. We put it together from two sources, and both are named in it:

- From the files of the round, by `how_long.py`: the number of the computer, its processor, what `./try check` says, when the last answer came, the longest wait, and for how long the machine had answered before the crash.
- From the page of the run, by `gh run view`: the run, the job, and for a computer that left no round its processor and why there is none.

Two things about the start of the machine are listed and decide nothing: for how long it had answered before the crash, and whether the log of the round says that virtax asked the machine to begin its program, got no answer in time and asked again. In the lost round it had answered for 13.1 s, and it had been asked again.

The files of every round that was lost, fell silent or has no verdict are kept here with its log, and `./try check` counts them again. Those of the rounds that went on, with their logs too, are one archive among the files of the release of that build. The list of all and the SHA-256 of every file are here.

## What we expect

0 lost. If one is lost, README.md says so, beside the number of all.

Without a loss this still does not show that there is none. A fault that comes once in 22 crashes stays hidden in 6 of 100 series of 60, because (21/22)^60 is 0.06. With 20 it would be 39 of 100.

## Ready to start (the release)

Fixed for commit de53afe1b208c09a2c00ff13f55d13dd59431939, the one that this page calls the release. Until 26 December 2026 this page named the build before it, 59704e324c8510093f8a6c4f6685b693088d2d46. No round had been played. The series runs on the branch `try/release`, and only when that very commit is published as a release. The commit there has `tests/qemu/release.txt`, which names the release and the SHA-256 of its files, and `./try` loads exactly those. The release's own tag cannot be used: it is the commit from which the build was made, so it cannot name the release, and a run from that tag plays nothing and says so, before and after the release. The first text of this page named the tag. That was changed on 25 December 2026, before any round. Before the trial the full id of the commit on `try/release` is written here, and the branch is not moved until the series is over.

It starts by hand, with the workflow `try.yml` dispatched on that branch, in this order:

1. The trial, one computer: `ask` 600, `at_once` 10, `computers` `[0]`. It is the trial of "What is played" above and is never counted.
2. After a trial that needed no change, the count: `ask` 600, `at_once` 10, `computers` `[1,2, ... ,110]` (the numbers 1 to 110).
3. If fewer than 60 crashes were judged, 30 more each time (`[111, ... ,140]`, then `[141, ... ,170]`, and so on) until 60 are judged or 200 computers are reached. Each number is used once, so no round is played again.

The command for one block:

```
gh workflow run try.yml --ref try/release \
  -f ask=600 -f at_once=10 \
  -f computers="$(python3 -c 'import json; print(json.dumps(list(range(1, 111))))')"
```

Nothing else changes for it to start: the workflow and the judge are already in this build, each job reads its own processor, and the machine gets 900 s to start.

## Changed before the first round

Changed on 31 December 2026, 03:11 UTC, before any round: the series is now fixed for commit 969a6ec051156c0d8bfe14d3482b19eb4f185a34, whose build is published as the release `build-969a6ec05115`. The commit that the part above names, de53afe1b208, was never published as a release. So the series could not begin, and no round of it was played under the old text. Nothing above this heading was changed. Where it speaks of the release or its commit, this one is meant now.

- **The branch.** `try/release` is at commit fead4a5fc5fd1b25ac151ae6fe4ef6c1b36f50f2. Its `tests/qemu/release.txt` names the release and the SHA-256 of its files. The branch is not moved until the series is over.
- **The programs.** Those of that commit play the rounds and judge them. `try` and `tests/rounds/how_long.py` are the same as at de53afe1b208. `./try check` got a stricter rule since then for rounds with virtax alone, and none of these is played here. The workflow got a job for runs without `ask`, and it prints the words of the judge when a round went wrong. The scripts that make the server and install the build were changed too.
- **What was known before.** In run 52880081522 of 31 December 2026, an ordinary `./try`, one round with this build on a computer of GitHub carried on. Its first caller was not asked for 600 s. It is not one of the computers here.
- **A run that starts by itself.** A push of the branch starts an ordinary run of `./try` (`on: push` in the workflow). It is not the trial and not one of the 110 computers. It is listed apart, whatever comes out.
- **The archive.** This series does not touch the release. So the files of the rounds that went on, with their logs, are one archive in this folder and not among the files of the release. If it is larger than 30 MB, this page says where it is instead. The log of a round is what its job printed.
