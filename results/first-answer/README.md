# How long a machine takes to its first answer on GitHub's public computers

25 December 2026, <https://github.com/StephenSook/as-you-were/actions/runs/51735917112>: 272 starts in 17 jobs, each on a computer of its own: 3 with an EPYC 7763, 4 with an EPYC 9V45, 10 with an EPYC 9V74. Computers with a processor by Intel ended at once, because our build keeps machines only on processors by AMD.

On each computer both sides took turns, the one, the other, the other, the one and so on: virtax v0.1.19 alone, and our build of commit f8ffffaf5. Each start had a new virtual server and one new machine in it, as `./try` makes them, and one caller. No crash is in it. `./try` waits 300 s for the machine and 300 s more for its first answer, and so did this.

These computers are virtual ones. The server is a virtual computer in one, and its machine one more inside that. So no time from here is a measurement of our build on a server.

## Did the machine answer?

A first begin is the order to the machine's init to start its program. The worker breaks it off after 20 s without an answer and gives it again. The monitor ends the connection, and the order with it, when init does not answer a ping for 5 s.

| Processor | Side | Starts | Answered in time | No machine in 300 s | A machine, but no answer in 300 s more | Stopped by itself | A begin cut off | by the 20 s | by the ping |
|---|---|---|---|---|---|---|---|---|---|
| 7763 | alone | 24 | 24 | 0 | 0 | 1 | 13 | 9 | 5 |
| 7763 | ours | 24 | 1 | 8 | 15 | 1 | 24 | 20 | 19 |
| 9V45 | alone | 32 | 32 | 0 | 0 | 0 | 0 | 0 | 0 |
| 9V45 | ours | 32 | 32 | 0 | 0 | 1 | 5 | 4 | 1 |
| 9V74 | alone | 80 | 80 | 0 | 0 | 1 | 4 | 4 | 0 |
| 9V74 | ours | 80 | 79 | 0 | 1 | 2 | 41 | 22 | 22 |

6 machines answered and stopped by themselves within seconds. 6 of them are among the 87 starts with a begin that was cut off, 0 among the 185 others. When that order is cut off, virtax v0.1.19 can start the program twice, and a second one that finds its port taken ends the machine (`../started-twice`). virtax's makers have a repair of their own open, [#2053](https://github.com/boxd-sh/virtax/pull/2053). Whether that happened here is not known: we asked for the machine's own log by its name, and virtax knows it by its id only.

## How long?

From the order for the machine to its first answer, the middle one of the starts. The range is the one in which the ratio lies in 95 of 100 draws of the same starts.

| Processor | Ours | virtax alone | Ours took |
|---|---|---|---|
| 7763 | most gave none in time | 183 s | not reckoned |
| 9V45 | 65.5 s | 32.5 s | 2.02 times as long (1.72 to 2.47) |
| 9V74 | 136.5 s | 63.5 s | 2.15 times as long (1.81 to 2.75) |

"Slower" was only to be said when the exact test for two shares or the rank test gives below 5 percent by chance. That stood in the workflow before the first job. It is so on each of them (`compared.txt`).

## What did the machines do until then?

KVM's counts of each machine, read once after its start was judged, and the processor time of its monitor. The middle of the starts whose monitor still ran then (`counts.txt`).

| Processor | Side | Starts | Page faults | Exits to its devices' memory | Interrupts handed in | Exits | Time in the machine for each exit | Time in the server's kernel for each exit |
|---|---|---|---|---|---|---|---|---|
| 7763 | alone | 23 | 43,773 | 2,100 | 174,517 | 644,297 | 360 us | 31 us |
| 7763 | ours | 23 | 42,759 | 2,100 | 340,704 | 1,334,796 | 457 us | 40 us |
| 9V45 | alone | 32 | 43,564 | 2,100 | 31,299 | 165,990 | 234 us | 44 us |
| 9V45 | ours | 31 | 43,867 | 2,100 | 61,718 | 251,684 | 312 us | 59 us |
| 9V74 | alone | 79 | 43,730 | 2,100 | 66,393 | 271,386 | 278 us | 37 us |
| 9V74 | ours | 78 | 43,820 | 2,100 | 126,772 | 483,760 | 373 us | 48 us |

So the work is nearly the same on both sides, and each exit takes 27 to 34 percent more of the processor with our build. virtax's Linux for machines asks for up to 1000 clock ticks a second, and the interrupts handed in are about that many. So a start that takes longer has more of them, and of the exits. How many exits belong to the clock was not counted.

## The same with one level less

On our own test server, where the virtual server runs on a real computer, our build is not slower there. From the start of a machine to init's answer it took 1.4 to 2.3 s in 10 starts, and with virtax alone 1.4 to 3.3 s in 10 starts. With the server's drive held to 800,000 bytes a second it took 60.7 to 70.2 s in 10 starts, and alone 66.5 to 78.4 s in 10 starts. The sides were not played by turns there. Those starts are in `../started-twice`.

## What this does not show

Why our build is slower there. How it is on other computers with the same processor. Whether a machine that did not answer in time would have answered later.

Our build of commit 9201a574d and later lets that order go on when the one who gave it hangs up, so that the program is not started a second time. It does not make a start faster, and it did not play here.

## Files

- `starts.txt`: one line for each start, as the run printed it.
- `tries.txt`: each try of the worker to begin the machine's program, from the server's journal, and the machine's state at the end. "stopped to running" is a machine whose program had not begun yet.
- `cuts.txt`: the first table for each start. "?" stands for what is not known.
- `counts.txt`: what KVM and Linux had counted for each start.
- `compared.txt`: the times of both sides, compared.

The scripts are not in this tree. The run used `tests/rounds/starts.sh` and `tests/rounds/starts/` of [commit a1d77d8db](https://github.com/StephenSook/as-you-were/tree/a1d77d8db5/tests/rounds), with the workflow that fixes what may be said. `cuts.txt` was made with `twice.py` and `compared.txt` with `first.py` of [commit 8abba5863](https://github.com/StephenSook/as-you-were/tree/8abba5863cb9619780ad77409250e7940e5c327d/tests/rounds/starts). Everything that each server said is in the files of the run, for as long as GitHub keeps them.
