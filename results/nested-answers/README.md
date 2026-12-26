# How long one question to a machine takes on a public computer

A caller asks one machine without a pause, over one connection, and the time to each answer is counted. The server is a virtual computer with 4 processors on one of GitHub's public computers, which is a virtual computer itself. So the machine is one computer inside two others, and each time below is one of that kind. An ordinary server is not measured here. <!-- not a result: what was played -->

Each computer played two halves with virtax 0.1.19: virtax alone, and with our build of commit f8ffffaf5. In our half `raise-watch`, the program that asks once a minute whether a second Linux still waits for a crash, was off in one state, on as installed in another, and started by hand in three more: a quiet look, a look at everything, and the look of the day in its twelve parts. No crash was ordered. It was run 51741848345 on 25 December 2026, with four jobs. <!-- not a result: what was played -->

## Two computers with an AMD EPYC 7763, one round on each

| | Job 4: our build first | Job 1: virtax alone first |
|---|---|---|
| The machine's first answer, virtax alone | after 140 s | after 143 s |
| The machine's first answer, our build | after 872 s | after 1,344 s |
| An answer in the middle, virtax alone | 50 ms | 63 ms |
| An answer in the middle, our build as installed | 247 ms | 450 ms |
| An answer in the middle, our build with `raise-watch` off | 247 ms | 479 ms |
| Over 1 s, virtax alone | 0 of 1,901 | 0 of 1,638 |
| Over 1 s, our build as installed | 61 of 1,513 | 116 of 798 |
| Over 1 s, our build with `raise-watch` off | 26 of 1,000 | 75 of 477 |
| Over 1 s, our build, ten looks at everything ordered | 26 of 573 | 29 of 136 |
| The longest answer, virtax alone | 0.50 s | 0.55 s |
| The longest answer, our build as installed | 5.24 s | 21.46 s |
| The longest answer, our build with `raise-watch` off | 3.35 s | 21.09 s |

<!-- not a result: the table repeats the sums of sum-1.txt and sum-4.txt, and the starts of log-1.txt and log-4.txt -->

- The first answer is counted from the order for the machine. So its time holds the machine's net, `machine create`, its port, and then the caller, who began anew after each try without an answer. A try waited one second, later a tenth of the time that the caller had asked so far. How the time divides between these steps was not written down. <!-- not a result: beat.sh and plain.py in commit c9fcceedf -->
- On this processor a machine of our build answers about five to eight times more slowly than one of virtax alone, in this place. The order of the halves is not the reason: job 1 played them the other way round. <!-- not a result: 247 to 50 and 479 to 63 ms, from the table -->
- **We had written down before the run that no answer would take over a second with the new, quiet looks. That did not hold.** Such answers came as installed, and with `raise-watch` off too. So on this processor the looks are not their only cause. <!-- not a result: the prediction stands in commit c9fcceedf of the branch look/quiet -->
- Beside a look at everything the answers were long in job 4: 24 of the 26 over a second were asked while one ran or just before or after it. In job 1 it was 9 of 29, so there it says little. <!-- not a result: the last numbers of the state whole in sum-4.txt and sum-1.txt -->
- Why our build is slower there is not known. The longest answer of all took 28.9 s, in job 1 while looks at everything were ordered. Some callers do not wait that long. <!-- not a result: the state whole in sum-1.txt -->

## The other two jobs

- Job 3 had an AMD EPYC 9V74. virtax alone gave 3,180 answers, 19 ms in the middle and none over a second. Our half has no answers and says nothing about our build: the test's own caller gave its connection one second to open, right after the machine's first answer, and then asked no more. That was a fault of the test. <!-- not a result: sum-3.txt, and what the caller wrote -->
- Job 2 had a processor by Intel, on which our build keeps no machines, and played nothing.

## What this does not show

- How long an answer takes on a real server, or in a virtual server on a real one.
- How often this comes. It is one round on each of two computers.
- Whether the quiet looks are better than the old ones on this processor. The old ones were never measured on it.

## Files

- `answers-1.txt`, `answers-3.txt`, `answers-4.txt`: a line for each answer: the state, the second at which it was asked, the milliseconds that it took. `all` is our build as installed, `no-watch` the same with `raise-watch` off. In the last state of our half the last line is a question that was still open when the caller stopped.
- `looks-1.txt`, `looks-3.txt`, `looks-4.txt`: a line for each look: which, and the seconds of its start and end.
- `sum-1.txt`, `sum-3.txt`, `sum-4.txt`: what the job itself summed up.
- `log-1.txt`, `log-3.txt`, `log-4.txt`: the processor, how fast the computer's drive wrote, and when each half was ready.
