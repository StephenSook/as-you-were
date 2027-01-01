# A server crashes under a machine with three disks

Before this test every machine that I crashed had one disk. Here one has three: a first disk that it starts from, a second one that
it was made with, and a third one that virtax attached while it ran. Seven writers in it write line after line on the three disks,
and each line is flushed before its number is said to a caller outside. Then Linux on the server panics, and my second Linux runs
the machine on.

**All 3 rounds passed.** None of the seven connections was opened again, and no number is missing on any of them. Every line that was
confirmed is on its own disk, in its order and with its SHA-256, and no line of another disk is there.

This is build de53afe1b208c09a2c00ff13f55d13dd59431939, and the result stands for that build.

[`orders.txt`](orders.txt) is the plan: the number of rounds, the programs with their SHA-256, and what counts as a pass. It was
public at 06:02 UTC on 26 December 2026. The three panics came at 07:01:31, 07:03:20 and 07:05:13. Each round was played once, all
that was planned was played, and the programs were not changed in between.

The files name the commit `b6d82fbcc8fc` for the three rounds and `bf7f6e2a8740` for the control. Both are public, on the branch
[`wip/disks`](https://github.com/StephenSook/as-you-were/commits/84f9c188dc9b72a62e5a180d45f595af62400adc) of this repository, and not in the history that
this page belongs to.

The server is a virtual one. It was made new for these rounds, and all three ran in one QEMU process, started once at 07:00:51. Before
the second and the third round only the Linux in it was restarted, in the usual way, and each round had a new machine.

| Round | Disk | Lines before the crash | Lines after it | Confirmed lines on the disk | A line in the middle, ms | The line that was open, ms |
|---|---|---|---|---|---|---|
| 1 | first | 6,546 | 3,394 | 10,570 of 10,570 | 4.9 | 2,780 |
| 1 | second | 6,473 | 3,346 | 10,406 of 10,406 | 4.9 | 2,917 |
| 1 | third | 8,166 | 479 | 9,412 of 9,412 | 4.9 | 2,729 |
| 2 | first | 3,227 | 3,252 | 10,729 of 10,729 | 4.8 | 1,619 |
| 2 | second | 3,098 | 3,198 | 10,533 of 10,533 | 5.0 | 1,685 |
| 2 | third | 3,884 | 345 | 9,391 of 9,391 | 4.8 | 1,668 |
| 3 | first | 3,225 | 2,621 | 6,552 of 6,552 | 4.6 | 1,570 |
| 3 | second | 3,140 | 2,646 | 6,432 of 6,432 | 4.8 | 1,595 |
| 3 | third | 3,859 | 3,202 | 7,962 of 7,962 | 4.7 | 1,603 |

"The line that was open" was begun before the crash and confirmed after it. It is the longest one on that disk. "Lines after it" are
those from after the server was back, and that is when both outside callers had seen its new Linux: 6.8, 17.0 and 5.0 s after the order
to crash. In round 2 one of them saw it after 4.9 s and the other only after 17.0 s. What was confirmed between the crash and that
moment is only in the number of all confirmed lines.

On the third disk of rounds 1 and 2 there are few lines after that. It is a rule of the writers and no stall of the disk: once a file
has 96 MiB, its writer waits 0.1 s after each line ([`disks_guest.py`](../../tests/rounds/disks_guest.py), `SLOWLY`).

| Round | Judge | No word of any writer, ms | Silence of machine A, ms | Silence of machine B, ms |
|---|---|---|---|---|
| 1 | PASS | 2,679 | 2,938 | 2,974 |
| 2 | PASS | 1,607 | 1,848 | 1,756 |
| 3 | PASS | 1,569 | 1,773 | 1,733 |

Machine B stood beside it on the same server, with one disk. The silences are those that the outside caller of every other round
heard, and [`judge.py`](../../tests/rounds/judge.py) judged A and B as it does there.

Round 1 waited longer than the two after it: its open lines took 2.7 to 2.9 s, and theirs 1.6 to 1.7 s. I don't know why.

Round 2 had a small load of mine beside it: from 07:03:00 to 07:03:52 a program read the files of round 1 on one processor of the same
computer, and the panic came at 07:03:20. That was my slip.

## What came before the rounds

[`control`](control) is virtax 0.1.19 alone: one crash with the same programs, at 05:28 UTC, before the plan was public. Both machines
and all seven connections were lost, as they had to be. Before it there was one crash with an earlier build of mine, at 05:14 UTC. It
passed. The plan names both, and they are in no number.

## What this does not show

- One virtual server on one computer, and one crash in each round. No real server is in this result.
- The disks lay on that server's own drive. More than one disk was not tried in a cluster with a pool.
- The crash is a panic by `sysrq`. The machine had 2 processors, and ext4 on each disk.
- No machine with three disks went through two crashes.

## Count it again

```
python3 tests/rounds/disks_judge.py results/three-disks/three-disks-*
python3 tests/rounds/disks_page.py results/three-disks/three-disks-*
```

The first gives the verdicts from the raw files, the second the two tables above. Each `three-disks-N` holds what every connection
said (`heard-*.txt`), what was read on each disk (`disk-*.json`), the log of the machine's own Linux (`dmesg.txt`), and the rounds of
the outside caller with both machines (`1-panic`, `2-panic`).
