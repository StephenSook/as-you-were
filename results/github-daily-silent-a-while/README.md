# The run of each day on 30 December 2026: silent for a while later

Until 1 January 2027 the workflow `try` ran once a day on a computer of GitHub, with virtax v0.1.19 as its makers publish it and nothing of mine. On 30 December 2026 GitHub shows that run as red: <https://github.com/StephenSook/as-you-were/actions/runs/52745218925>, job `try (1)`, commit 240f75424e9376737202230a373ef10906966d73. <!-- not a result: the run and its commit -->

## What came

- The crash took everything, as it has to: the caller's open connection fell silent, the server started anew, and the value in the machine's memory was gone.
- The order to crash took long to arrive. The machine still answered 2.27 s after the order, and 2.31 s after it no panic was on the console yet. <!-- not a result: from round/caller.jsonl and round/meta.json here -->
- The machine was started anew, and a new connection was answered 149.5 s after the order. <!-- not a result: from round/after.jsonl here -->
- Then it answered nothing for 29 s, from 222 s to 251 s after the order, and after that it answered again. <!-- not a result: from round/deaf.jsonl here -->

Why the new machine fell silent for that time is not known. The server was a virtual computer inside a virtual one, with an AMD EPYC 7763, and its machine one more inside that, so I do not take it for a finding about virtax. <!-- not a result: from round/meta.json here -->

The run of each day plays only the half with virtax alone. It says nothing about my build.

## The judge was wrong about this round

`round/report.txt` is what the judge said that day: no result, because the old connection "had still answered after the crash". It took each answer later than two seconds after the order for one from after the crash. Here the order needed longer than that. Since 30 December it counts the two seconds from the last look at the console that had no panic yet, for virtax alone. With that rule the connection counts as silent, and the round is red for the 29 s. No other round with virtax alone in `results/` got another verdict from the change. <!-- not a result: settings of tests/rounds/plain.py, and a recount -->

## The files

`round/` has the files of the round as the run gave them out, in its artifact `try`. Count them again, on any computer with Python: `./try check results/github-daily-silent-a-while/round`. It ends with 1, for the 29 s.
