# The run of each day on 28 December 2026: silent later

Until 1 January 2027 the workflow `try` ran once a day on a computer of GitHub, with virtax v0.1.19 as its makers publish it and nothing of mine. On 28 December 2026 GitHub shows that run as red: <https://github.com/StephenSook/as-you-were/actions/runs/52303743223>, job `try (1)`, commit e24a6017216490f4dec0b9dad8543aa305f3f7f9. <!-- not a result: the run and its commit -->

## What came

- The crash took everything, as it has to: the caller's open connection fell silent, the server started anew, and the value in the machine's memory was gone.
- The machine was started anew, and a new connection was answered 70.9 s after the crash. <!-- not a result: from report.txt here -->
- Then none of 144 new connections to the machine was answered, from 76 s to 201 s after the crash. <!-- not a result: from report.txt here -->
- At the end virtax gave the phase of the machine as `stopped` (`phase_after` in `meta.json`).
- The judge counts it so: "1 rounds with virtax v0.1.19: 0 lost everything, 0 did not, 1 silent later". So `./try` ended with 1, and the run is red. <!-- not a result: from report.txt here -->

The machine that was started anew fell silent later, and why is not known. The server was a virtual computer inside a virtual one, with an AMD EPYC 9V74, and its machine one more inside that, so I do not take it for a finding about virtax. <!-- not a result: from meta.json here -->

The run of each day plays only the half with virtax alone. It says nothing about my build.

## The files

`round/` has the files of the round as the run gave them out, in its artifact `try`. Count them again, on any computer with Python: `./try check results/github-daily-silent-later/round`. It ends with 1, for the reason above.
