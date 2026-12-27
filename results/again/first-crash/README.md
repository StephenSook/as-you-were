# Why is the second Linux slow after some crashes?

Three rounds on 27 December 2026, each with one crash of a virtual server that was made anew for it. They were played one after the other
on the same computer. They are controls and no counted series, and no real server is among them. An
[older page](https://github.com/StephenSook/as-you-were/blob/77fe7b3ac6491bd5700e59a354bb0872c6f5beae/results/first-crash/README.md) asks about first crashes too, with
four crashes of the release a day before. What it says for and against this one stands below.

**What was asked.** In a round of that night, which is not here, a new build took 1.4 s after the first crash from the start of its storage
server until its network was there, and 0.3 s after the second. In the ten crashes of [the series before](../ten) that had taken 0.3 to
0.4 s each time. Did something that we had joined since then make it slower?

**What we expected**, written down at 00:38:55 UTC, before the rounds (these times are our word): the release is as slow as the newer build, both 0.5 s or more. The
reason is the memory that is set aside for the second Linux. Nothing touched it before the crash, so the computer outside has to find and clear each
page of it while the second Linux starts. If QEMU takes all of the server's memory before it starts the server, that step takes less than
0.45 s.

| Folder | Began, UTC | Build | The server's memory | Storage server to network, ms | asks: silence, ms | listens: silence, ms | protected again after, s |
|---|---|---|---|---|---|---|---|
| [`release`](release) | 00:51 | the release, de53afe1b | as usual | 1,622 | 3,421 | 2,668 | not at all: it has no `raise grow` |
| [`joined`](joined) | 00:53 | 376e6b61b | as usual | 1,773 | 3,266 | 3,323 | 11.0 |
| [`joined-memory-given`](joined-memory-given) | 00:55 | 376e6b61b | taken by QEMU before the start (`-mem-prealloc`) | 414 | 1,625 | 1,649 | 6.3 |

In all three the machine ran on, and both connections stayed open. All three servers had 8,448 MiB and 4 processors, the kept region had
2 GiB, and the crash came on processor 3. `server.txt` in each folder has that, and the hashes of the programs that the server had;
`steps.txt` has the number of processors. Two things are our word, because no file here shows them: that the switch of QEMU was set, and that
the programs of the two later rounds were made from the commit 376e6b61b, which is not public yet. `release` has no `rounds.txt`: the test
waits until a server calls itself protected again, and the release never does that.

**What came.** The three numbers are on the sides of 0.5 and 0.45 s where we had expected them. The release was slow too, so what we joined
is not needed for that. Whether it adds something is open, see below. With the memory taken before, the step took a quarter of the time of
the round `joined`, and the machine was silent for half as long.

## What this shows, and what it does not

- It points to memory that is touched for the first time as a part of the silence. It does not prove it. It is one round of each kind, the
  round with the memory given was played last, and the computer had other work, which was not the same in the three.
- **The newer build may still be slower in this step.** The [rounds of the restart](../restart) had the release, and another joined build:

  | The same step, in ms | the release | a joined build, 6db2bdf1b |
  |---|---|---|
  | first crash of a new server | 1,241, 1,308, 1,387, 1,770 | 1,622, 1,789, 2,190, 2,383, 2,487, and later in the night 973 |
  | first crash after a later usual start | 549 to 645 in 5 crashes, the middle one 614 | 675 to 761 in 13 crashes, the middle one 732, and later in the night 456 |

  Of the six servers of the joined build one had `raise grow` switched off, and four had one word more in their program `raise`. One of these
  four had a BIOS, and all others had UEFI. The servers of the two builds also differed in size: 8,448 MiB with 1 GiB kept, and 9,472 MiB with 2 GiB kept. A control with both builds on
  servers of one size is planned. Its rule stands in our notes, which are not public.
- The older page had the release too: 1,320 ms at the first crash of one server, 824 and 565 ms at the two after it, and 656 ms at
  the first crash of another. It also shows how much memory QEMU took from the computer in each round: 2.1 and 2.4 GiB more at the first
  crashes, and 0.5 and 0.2 GiB at the later ones. The growth fits memory that is touched for the first time. The times do not follow it: the
  crash with the most new memory, 2.4 GiB, took 656 ms, and one with 0.5 GiB took 824. The older page says that it does not know the
  cause, and we do not know it either.
- It is not true of each first crash. In the ten the step took 373 ms at the first crash and 276 to 373 ms at the later ones, and in the
  [control](../control) and the [trial](../trial) before them 399 and 337 ms at the first. The load of the computer was 0.4 to 1.6 in
  the ten, and 4.6 to 7.1 when these three began.
- It is not true of first crashes alone. On servers of [other sizes](../shapes), beside much other work, the second crash was slow too, and
  on one server the third. The load alone does not tell the slow ones from the fast ones there.
- We read off that this switch makes QEMU take all of a server's memory at its start ([`memory-given.txt`](memory-given.txt)). We did
  not read it off for the server of the round itself.
- On a real server Linux has the memory itself, and nothing outside hands it out. None was in these rounds. In the crashes
  of real servers whose files are on this branch the step took 565 to 594 ms, in 9 crashes ([one](../../rented-1), [two](../../rented-controls-1), [three](../../metal)).
- `joined-memory-given` has 320 MiB that stay away, and `joined` has 352. We had not expected a difference. The usual start puts the second
  Linux at another address each time. Linux takes memory in whole blocks of 128 MiB, and of a block in which the second Linux woke the rest
  stays away. `steps.txt` names each of these pieces.

## Count it again

`tests/rounds/test_again_first_crash.py` holds the table against the files. `steps.txt` is what our program in the second Linux wrote down, in ms
since it began. `asks.txt.xz` and `listens.txt.xz` have one line for each answer; the second number is when it came, in ns. The
silence is the longest time between two of them.
