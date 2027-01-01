# The run of each day on 29 December 2026: silent before the crash

Until 1 January 2027 the workflow `try` ran once a day on a computer of GitHub, with virtax v0.1.19 as its makers publish it and nothing of mine. On 29 December 2026 GitHub shows that run as red: <https://github.com/StephenSook/as-you-were/actions/runs/52523537675>, job `try (1)`, commit df138489a02418ff1077b248e35e840dd9dc6e4d. <!-- not a result: the run and its commit -->

## What came

- The machine answered 46 questions in the first five seconds of its caller, and then none for 34 s, until the caller gave up. <!-- not a result: from round/caller.jsonl here -->
- At its other port it answered a first look, and nothing to the second one, which asked for 32 s. <!-- not a result: from round/deaf.jsonl here -->
- So no crash was ordered. `./try` ended with 2, which is "no result", and the run is red.

This round says nothing about what a crash does, with or without virtax. Why the machine fell silent is not known. The server was a virtual computer inside a virtual one, with an AMD EPYC 7763, and its machine one more inside that. The same was seen there before: `docs/LIMITS.md`, "What `./try` does and does not show". <!-- not a result: from round/meta.json here -->

The message of the run says that at its other port the machine "answered nothing". That was wrong, it had answered the first of the two looks. The message was put right on 30 December.

The run of each day plays only the half with virtax alone. It says nothing about my build.

## The files

`round/` has the files of the round as the run gave them out, in its artifact `try`, and `try.log` is the log beside it. Count them again, on any computer with Python: `./try check results/github-daily-silent-before/round`. It ends with 2, for the reason above.
