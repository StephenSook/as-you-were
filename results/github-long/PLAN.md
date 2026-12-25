# A longer look on GitHub's public computers: what is fixed before its first round

State: written on 25 December 2026, before any round of it. Nothing below has a result yet.

## Why

In `results/github-ours` 22 crashes on such computers were judged, and one is LOST: its first caller, the one from before the crash, got its last answer 19.7 s after the crash. In 20 of the 21 others that caller was asked for a shorter time than that, so the same loss would not have shown there. Here it is asked for at least 600 s after the crash.

## What is played

- The build of the release, from a run of `.github/workflows/try.yml` started by hand on the release's tag: `ask` is 600. Each job is one new computer and plays one round, `./try ours --yes --ask 600`. The control with virtax alone is not played here.
- 40 computers. If fewer than 20 crashes were judged by then, 20 computers more, and again until 20 were. When it ends goes by the number of verdicts and never by what they say. All rounds of all computers count, also those after the twentieth.
- One computer before that, as a trial of the workflow. It is listed as the trial and is not counted, whatever comes out.

## Which computers

GitHub gives each job a computer by lot, and its processor is read before the round.

- Intel: not played. Our build keeps no machine there (docs/LIMITS.md). Listed as not played.
- AMD EPYC 9V45 and 9V74: played.
- AMD EPYC 7763: played too, and counted with the others, though the daily run of `./try` leaves it out. The lost round was on one. Of the 10 rounds with our build on it so far, 3 had no machine that answered within 900 s, and in 2 the machine fell silent before a crash was ordered. Its machine gets 900 s to start here as well. The result is given for all processors together and for this one by itself.

## What counts

The judge is the one of every round, `./try check`, and nothing in it is changed for this. `tests/rounds/how_long.py 600 <folder>...` makes the list, and can only be stricter.

- **Went on:** `./try check` says CARRIED ON, the first caller got an answer 600 s or more after the crash, and it never waited 120 s or longer for one.
- **Lost:** a crash was planted and judged, and it is anything else than that. Also HALF DEAF, SILENT, WAS SILENT and STARTED ANEW.
- **Silent without a crash:** the machine fell silent before the crash was ordered. That is no crash, so it is not among the judged ones. It is a fault all the same and gets its own number beside them.
- **No verdict:** INCOMPLETE, INVALID, no machine in time, or a job that GitHub ended. Listed with the reason.

No round is played again and none is left out. The list has every computer: run, job, processor, what `./try check` says, when the last answer came and the longest wait. The files of every lost or silent round are kept here, and `./try check` counts them again.

## What we expect

0 lost. If one is lost, README.md says so, beside the number of all.

Without a loss this still does not show that there is none. A fault that comes once in 22 crashes stays hidden in 39 of 100 series of 20, because (21/22)^20 is 0.39.
