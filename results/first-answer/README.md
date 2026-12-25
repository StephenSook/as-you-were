# How long a machine takes to its first answer on GitHub's public computers

Two runs of 25 December 2026. Both sides took turns on each computer, the one, the other, the other, the one and so on: virtax v0.1.19 alone, and our build. Each start had a new virtual server and one new machine in it, as `./try` makes them, and one caller. No crash is in it. `./try` waits 300 s for the machine and 300 s more for its first answer, and so did these runs.

| Folder | Our build | Run | Computers | Starts |
|---|---|---|---|---|
| `9201a574d` | with the repair of a start that is cut off | [51752171487](https://github.com/StephenSook/as-you-were/actions/runs/51752171487) | 5 with an EPYC 7763, 5 with an EPYC 9V45, 11 with an EPYC 9V74 | 336 |
| `f8ffffaf5` | before it | [51735917112](https://github.com/StephenSook/as-you-were/actions/runs/51735917112) | 4 with an EPYC 7763, 4 with an EPYC 9V45, 10 with an EPYC 9V74 | 288 |

Each job had a computer of its own. Those with a processor by Intel ended at once, because our build keeps machines only on processors by AMD. These computers are virtual ones. The server is a virtual computer in one, and its machine one more inside that. So no time from here is a measurement of our build on a server.

A begin is the order to the machine's init to start its program. The worker breaks it off after 20 s without an answer and gives it again. The monitor ends the connection, and the order with it, when init does not answer a ping: after 5 s in virtax v0.1.19 and in `f8ffffaf5`, and in `9201a574d` after 120 s until the first begin is answered. There the order goes on when the worker hangs up.

## What was foretold for the build with the repair, and did not come so

The predictions stand in the head of the workflow of [commit 8abba5863](https://github.com/StephenSook/as-you-were/tree/8abba5863cb9619780ad77409250e7940e5c327d), written before the first job.

1. "No try cut off by a ping". It was 2 of 168, both on one computer with an EPYC 7763 (`starts-15`, starts 2 and 14). init did not answer a ping for the 120 s that the repair allows. Whether the program began twice after that is not known: the 300 s were over, and the server was taken down.
2. On the 7763 no machine of ours was to answer in time. 5 of 40 did.
3. "About as many starts with a given-up try as before". On the 9V74 it was 52 of 88, before 22 of 80. Before, a ping ended the order in 22 starts there, and now such a one goes on until the worker's 20 s are over. On the 9V45 it was 0 of 40, before 4 of 32, and on the 7763 39 of 40, before 27 of 32.

## What came as foretold

- No program of ours was started twice: 0 of the 162 machines whose own log we have. In 85 of them the last try before init's answer was given up, which is where it can happen. Of 6 it is not known: 4 had not begun in time, and 2 gave neither an answer nor a log.
- By the rule written before, "fewer machines stop than with `f8ffffaf5`" may be said: 0 of 168 stopped by themselves, before 4 of 144, by chance 4.4 percent (one-sided exact test). It is close to the 5 percent of the rule, and the two runs had other computers.

virtax v0.1.19 alone was to be told beside it and stands in no test: on the same computers 8 of 168 machines had their program started twice, and of 1 it is not known. All 8 are among the 21 in which the last try before init's answer was given up. 4 machines stopped by themselves, all after such a try. In 3 of them the program that was started second said that its port was taken. The log of the fourth does not say why. virtax's makers took in a repair of their own on 25 December 2026, [#2053](https://github.com/boxd-sh/virtax/pull/2053), which is not in v0.1.21 yet; ours is another one in our tree. `../started-twice` shows the same on our own test server.

## Did the machine answer?

| Our build | Processor | Side | Starts | Answered in time | No machine in 300 s | A machine, but no answer in 300 s more | Stopped by itself | A try cut off | by the 20 s | by the ping |
|---|---|---|---|---|---|---|---|---|---|---|
| `9201a574d` | 7763 | alone | 40 | 40 | 0 | 0 | 2 | 20 | 17 | 5 |
| `9201a574d` | 7763 | ours | 40 | 5 | 4 | 31 | 0 | 39 | 39 | 2 |
| `9201a574d` | 9V45 | alone | 40 | 40 | 0 | 0 | 0 | 0 | 0 | 0 |
| `9201a574d` | 9V45 | ours | 40 | 40 | 0 | 0 | 0 | 0 | 0 | 0 |
| `9201a574d` | 9V74 | alone | 88 | 88 | 0 | 0 | 2 | 6 | 5 | 1 |
| `9201a574d` | 9V74 | ours | 88 | 87 | 0 | 1 | 0 | 52 | 52 | 0 |
| `f8ffffaf5` | 7763 | alone | 32 | 32 | 0 | 0 | 1 | 17 | 12 | 6 |
| `f8ffffaf5` | 7763 | ours | 32 | 1 | 13 | 18 | 1 | 32 | 27 | 26 |
| `f8ffffaf5` | 9V45 | alone | 32 | 32 | 0 | 0 | 0 | 0 | 0 | 0 |
| `f8ffffaf5` | 9V45 | ours | 32 | 32 | 0 | 0 | 1 | 5 | 4 | 1 |
| `f8ffffaf5` | 9V74 | alone | 80 | 80 | 0 | 0 | 1 | 4 | 4 | 0 |
| `f8ffffaf5` | 9V74 | ours | 80 | 79 | 0 | 1 | 2 | 41 | 22 | 22 |

A machine that stopped by itself had answered before. In the run with `f8ffffaf5` 4 of ours and 2 of virtax alone did. All 6 are among the 99 starts with a try that was cut off, none among the 189 others. Whether their program was started twice is not known: we asked for the machine's own log by its name, and virtax knows it by its id only.

Each machine's Linux came up, in all 312 starts of ours and in all 312 of virtax alone: init took the worker's connection (`tries.txt`). On the 9V45 and the 9V74 each of the 240 of ours had its machine, the latest after 137 s, and 2 of them gave no answer in the 300 s after that. Their Linux still refused the caller's connection at the end, so it ran, and the program had not opened its port.

## How long?

From the order for the machine to its first answer, the middle one of the starts. The range is the one in which the ratio lies in 95 of 100 draws of the same starts.

| Our build | Processor | virtax alone | Ours | Ours took |
|---|---|---|---|---|
| `9201a574d` | 7763 | 140.5 s | most gave none in time | not reckoned |
| `9201a574d` | 9V45 | 28 s | 55 s | 1.96 times as long (1.72 to 2.18) |
| `9201a574d` | 9V74 | 55.5 s | 151 s | 2.72 times as long (2.33 to 3.36) |
| `f8ffffaf5` | 7763 | 157 s | most gave none in time | not reckoned |
| `f8ffffaf5` | 9V45 | 32.5 s | 65.5 s | 2.02 times as long (1.72 to 2.47) |
| `f8ffffaf5` | 9V74 | 63.5 s | 136.5 s | 2.15 times as long (1.81 to 2.75) |

"Slower" was only to be said when the exact test for two shares or the rank test gives below 5 percent by chance. That stood in the workflows before the first job. It is so in each line (`compared.txt`). Which of the two builds is slower is not decided, on none of the three.

## What did the machines do until then?

KVM's counts of each machine, read once after its start was judged, and the processor time of its monitor. The middle of the starts whose monitor still ran then (`counts.txt`).

| Our build | Processor | Side | Starts | Page faults | Exits to its devices' memory | Interrupts handed in | Exits | Time in the machine for each exit | Time in the server's kernel for each exit |
|---|---|---|---|---|---|---|---|---|---|
| `9201a574d` | 7763 | alone | 38 | 43,804 | 2,100 | 137,242 | 556,758 | 340 us | 28 us |
| `9201a574d` | 7763 | ours | 40 | 43,421 | 2,100 | 352,446 | 1,415,056 | 460 us | 37 us |
| `9201a574d` | 9V45 | alone | 40 | 43,582 | 2,100 | 27,287 | 149,492 | 220 us | 51 us |
| `9201a574d` | 9V45 | ours | 40 | 43,740 | 2,100 | 53,394 | 222,562 | 297 us | 59 us |
| `9201a574d` | 9V74 | alone | 86 | 43,673 | 2,100 | 55,713 | 243,966 | 279 us | 40 us |
| `9201a574d` | 9V74 | ours | 88 | 43,824 | 2,100 | 136,470 | 504,452 | 382 us | 47 us |
| `f8ffffaf5` | 7763 | alone | 31 | 43,794 | 2,100 | 164,343 | 631,347 | 357 us | 29 us |
| `f8ffffaf5` | 7763 | ours | 31 | 42,548 | 2,100 | 330,144 | 1,312,218 | 461 us | 39 us |
| `f8ffffaf5` | 9V45 | alone | 32 | 43,564 | 2,100 | 31,299 | 165,990 | 234 us | 44 us |
| `f8ffffaf5` | 9V45 | ours | 31 | 43,867 | 2,100 | 61,718 | 251,684 | 312 us | 59 us |
| `f8ffffaf5` | 9V74 | alone | 79 | 43,730 | 2,100 | 66,393 | 271,386 | 278 us | 37 us |
| `f8ffffaf5` | 9V74 | ours | 78 | 43,820 | 2,100 | 126,772 | 483,760 | 373 us | 48 us |

So the work is nearly the same on both sides. With our build each exit takes 29 to 37 percent more of the processor in the machine, and 16 to 34 percent more in the server's kernel. virtax's Linux for machines asks for up to 1000 clock ticks a second, and the interrupts handed in are about that many. So a start that takes longer has more of them, and of the exits. How many exits belong to the clock was not counted.

## Which part of our build is it?

Nine more jobs, one server and one machine on each side (`parts.txt`, which says what each side was). A single start says little: on one 9V74 the three servers of virtax alone took 22.8, 41.9 and 46.5 s for their machine, and on one 7763 two of ours took 233.6 and 74.6 s.

- The words that our installer adds to the server's kernel line: with them virtax alone was more than 1.5 times slower on 1 of 6 computers. The smaller memory: on 1 of 6, and faster on 2. By the rule written before, neither is named.
- Keeping the machine: one of our build that is not kept took 0.57 to 1.30 times as long as a kept one on 5 computers. On the sixth its caller had no answer in 1500 s. Each exit took 16 to 28 percent more than the mean of virtax alone in one that is not kept (4 computers), and 9 to 28 percent more in a kept one (6).
- The copy of the first kept machine's files: made in larger pieces, `machine create` was 0.2 s shorter on one 7763. By the rule it is not the cause then. On the other 7763 it was 159 s shorter, which the copy cannot give: writing 96 MiB in the small pieces took 1.1 to 1.5 s (3 computers).
- Our module's hooks in KVM: with them off the first answer came after 0.94 and 0.87 times the time, on two computers with a 7763. By the rule nothing is decided. That side was still slower than virtax alone there.

With two starts of ours in these nine jobs the caller had no answer in 1500 s, one on a 7763 and one on a 9V74. Whether there was a machine is not known: the log does not say which step took too long, and the server was taken down before its own log was read. The reason is not known for either. Two things fit, and neither is shown. The caller gave up each try after 5 s and began anew, so a machine that needs longer for one answer never got it through. And on the 7763 a begin can be cut off again and again, which was so in all 13 of `f8ffffaf5` that had no machine in 300 s there. None of the 168 starts on a 9V74 in the two runs was like this. Both of these builds were without the repair.

## The same with one level less

On our own test server, where the virtual server runs on a real computer, our build is not slower there. From the start of a machine to init's answer it took 1.4 to 2.3 s in 10 starts, and with virtax alone 1.4 to 3.3 s in 10 starts. With the server's drive held to 800,000 bytes a second it took 60.7 to 70.2 s in 10 starts, and alone 66.5 to 78.4 s in 10 starts. The sides were not played by turns there. Those starts are in `../started-twice`.

## What this does not show

Why our build is slower there. How it is on other computers with the same processor: a few of each kind are no rate for all. Whether a machine that did not answer in time would have answered later. The repair is not made to make a start faster, and it is not shown that it does.

## Files

In the folder of each run:

- `starts.txt`: one line for each start, as the run printed it.
- `tries.txt`: each try of the worker to begin the machine's program, from the server's journal, and the machine's state at the end. "stopped to running" is a machine whose program had not begun yet.
- `cuts.txt`: for each start the tries that were cut off, and how often the program was started. "?" stands for what is not known.
- `counts.txt`: what KVM and Linux had counted for each start.
- `compared.txt`: the times of both sides, compared, and with `9201a574d` those of the run before it.

The scripts are not in this tree. The runs used `tests/rounds/starts.sh` and `tests/rounds/starts/` of commits [a1d77d8db](https://github.com/StephenSook/as-you-were/tree/a1d77d8dbd63a5f734ed32a4c011f25032fa2506/tests/rounds) and [8abba5863](https://github.com/StephenSook/as-you-were/tree/8abba5863cb9619780ad77409250e7940e5c327d/tests/rounds), with the workflows that fix what may be said. `cuts.txt` was made with `twice.py` and `compared.txt` with `first.py` of the second one. Everything that each server said is in the files of the runs, for as long as GitHub keeps them.
