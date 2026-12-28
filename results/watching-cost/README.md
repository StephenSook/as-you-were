# What our own guard cost the machines, and what a look of it costs now

An installed server asks itself about once a minute whether a second Linux still waits for a crash (`raise-watch.timer`). In the builds before commit efe74caec each of these looks read everything: all programs, the image, the module, the kernel's names. Now a look compares marks. It reads everything only when something changed, when the last answer is too old or in doubt, and every ten minutes while the server is not protected. Else it does so in parts once a day. <!-- not a result: what the program does, and a commit -->

## How it was found

On GitHub's public computers a machine of our build answered some questions only after more than a second. To find out why, a caller asked one machine without a pause over one connection, while parts of the server were taken out in turns: `raise-net` out and in again, the timer off, everything on, looks started by hand at moments that are not on the timer's beat, and each part of a look by itself. The build was that of commit 9f075e0ac. Two computers played it, each with an AMD EPYC 9V74 and our server as a virtual computer in it, the second one in the other order (run 51697843401, jobs 2 and 3). <!-- not a result: what was played -->

| | Seconds, job 2 and job 3 | Answers over 1 s | Longest answer |
|---|---|---|---|
| The timer off | 380 and 380 | 0 and 0 | 0.46 s and 0.84 s |
| All as installed | 380 and 380 | 3 and 2 | 2.57 s and 1.55 s |
| Looks at everything by hand, ten on each | 153 and 134 | 5 and 5 | 2.83 s and 2.13 s |
| Each part of a look by itself, four times | 501 and 484 | 3 and 3 | 1.82 s and 1.59 s |

<!-- not a result: the table counts the lines of answers-2.txt and answers-3.txt -->
While each of these 21 questions waited for its answer, a look at everything ran. No answer over a second was seen without one. <!-- not a result: counted in answers-2.txt and looks-2.txt, answers-3.txt and looks-3.txt --> Of the parts by themselves only `raise loaded` did it, and that is nearly the whole look.

## What a look costs

`tests/qemu/quiet.sh` counts it on the lab's computer, in a virtual server with 4 processors that keeps machines and has none. `before.txt` is the build of commit ee9d613b0, `after.txt` the one of commit f8ffffaf5. The middle of five looks, and the worst of them: <!-- not a result: what was counted -->

| | Before, each minute | Now, each minute | Now, a look at everything |
|---|---|---|---|
| Programs started | 74, at worst 82 | 3, at worst 3 | 74, at worst 74 |
| Read | 498,590 KiB | 62 KiB | 499,077 KiB |
| Time | 630 ms, at worst 773 | 7 ms, at worst 8 | 353 ms, at worst 358 |

<!-- not a result: the table repeats the FACT lines of before.txt and after.txt -->
The two builds were not counted in the same hour, and other work ran on that computer. So the times say in which order they are, and not how much faster one is. The programs and the bytes do not depend on that. <!-- not a result: what the times are worth -->

The look of each day is spread over the looks of twelve minutes, and its longest part took 1,673 ms. In the cases that the test plants after that one the longest part took 2,146 ms, and where such a look had to make a new image, 4,148 and 6,511 ms. So once a day, and after a change, this server still has some seconds of work of ours. <!-- not a result: the FACT line daily-look-part-ms of after.txt, and its lines that begin with part -->

The other checks of that test ask for what the build from before did not have, so 22 of them fail in `before.txt`. Only its counts are used here. <!-- not a result: the last lines of before.txt -->

## What this does not show

- Whether the answers over a second are away with the new looks. That has to be played on the public computers again, and was not yet.
- How a part of the look of each day, which still reads much, shows in the answers of a machine.
- How often a caller of an ordinary server waited like that. These were servers of 4 processors in a virtual computer of 4, on two computers of one kind. An AMD EPYC 7763 was not among them. <!-- not a result: what was not played -->
- Why a question takes longer in the middle with our build than with virtax alone: 40 against 17 ms on job 2 with the timer off. Our looks are not the reason. <!-- not a result: the middle of the state no-watch in sum-2.txt, and of the state alone -->

## Files

- `answers-2.txt`, `answers-3.txt`: a line for each answer: the state, the second at which it was asked, the milliseconds that it took.
- `looks-2.txt`, `looks-3.txt`: a line for each look or part of one: which, and the seconds of its start and end.
- `sum-2.txt`, `sum-3.txt`: what the job itself summed up.
- `before.txt`, `after.txt`: the output of `tests/qemu/quiet.sh`, with the times at which it began and ended on the lab's computer. In `before.txt` the names of the counts got `-before` at their end, so that each name is there once. While `after.txt` was in its last ten minutes, in which only the timer runs, Ubuntu brought that computer's own programs up to date. The counts of the table were made before. <!-- not a result: which files, and what happened beside the run -->
