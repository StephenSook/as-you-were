# Why is the second Linux slow after some crashes?

Three rounds on 27 December 2026, each with one crash of a virtual server that was made anew for it. They were played one after the other
on the same computer. They are controls and no counted series, and no real server is among them. An
[older page](https://github.com/StephenSook/as-you-were/blob/77fe7b3ac6491bd5700e59a354bb0872c6f5beae/results/first-crash/README.md) asks about first crashes too, with
four crashes of the release a day before. What it says for and against this one stands below.

Later in that night I asked a second question with four more servers: is the newer build slower in one step, also when the crash is not the first
one? In a crash after a usual start it is, on four virtual servers, by 138 ms. [The control](#the-control-is-the-newer-build-slower) says what I measured, and why.

**What was asked.** In a round of that night, which is not here, a new build took 1.4 s after the first crash from the start of its storage
server until its network was there, and 0.3 s after the second. In the ten crashes of [the series before](../ten) that had taken 0.3 to
0.4 s each time. Did something that I had joined since then make it slower?

**What I expected**, written down at 00:38:55 UTC, before the rounds (these times are my word): the release is as slow as the newer build, both 0.5 s or more. The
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
`steps.txt` has the number of processors. Two things are my word, because no file here shows them: that the switch of QEMU was set, and that
the programs of the two later rounds were made from the commit 376e6b61b, a lab commit, not public under this id ([its id here](../../../docs/COMMITS.md)). `release` has no `rounds.txt`: the test
waits until a server calls itself protected again, and the release never does that.

**What came.** The three numbers are on the sides of 0.5 and 0.45 s where I had expected them. The release was slow too, so what I joined
is not needed for that. That it adds something was shown later, see [the control](#the-control-is-the-newer-build-slower). With the memory taken before, the step took a quarter of the time of
the round `joined`, and the machine was silent for half as long.

## What this shows, and what it does not

- It points to memory that is touched for the first time as a part of the silence. It does not prove it. It is one round of each kind, the
  round with the memory given was played last, and the computer had other work, which was not the same in the three.
- **These three rounds could not say whether the newer build is slower in this step.** The [rounds of the restart](../restart) had the release, and another joined build:

  | The same step, in ms | the release | a joined build, 6db2bdf1b, a lab commit too |
  |---|---|---|
  | first crash of a new server | 1,241, 1,308, 1,387, 1,770 | 1,622, 1,789, 2,190, 2,383, 2,487, and later in the night 973 |
  | first crash after a later usual start | 549 to 645 in 5 crashes, the middle one 614 | 675 to 761 in 13 crashes, the middle one 732, and later in the night 456 |

  Of the six servers of the joined build one had `raise grow` switched off, and four had one word more in their program `raise`. One of these
  four had a BIOS, and all others had UEFI. The servers of the two builds also differed in size: 8,448 MiB with 1 GiB kept, and 9,472 MiB with 2 GiB kept. The control
  below has both builds on servers of one size.
- The older page had the release too: 1,320 ms at the first crash of one server, 824 and 565 ms at the two after it, and 656 ms at
  the first crash of another. It also shows how much memory QEMU took from the computer in each round: 2.1 and 2.4 GiB more at the first
  crashes, and 0.5 and 0.2 GiB at the later ones. The growth fits memory that is touched for the first time. The times do not follow it: the
  crash with the most new memory, 2.4 GiB, took 656 ms, and one with 0.5 GiB took 824. The older page says that it does not know the
  cause, and I do not know it either.
- It is not true of each first crash. In the ten the step took 373 ms at the first crash and 276 to 373 ms at the later ones, and in the
  [control](../control) and the [trial](../trial) before them 399 and 337 ms at the first. The load of the computer was 0.4 to 1.6 in
  the ten, and 4.6 to 7.1 when these three began.
- It is not true of first crashes alone. On servers of [other sizes](../shapes), beside much other work, the second crash was slow too, and
  on one server the third. The load alone does not tell the slow ones from the fast ones there.
- I read off that this switch makes QEMU take all of a server's memory at its start ([`memory-given.txt`](memory-given.txt)). I did
  not read it off for the server of the round itself.
- On a real server Linux has the memory itself, and nothing outside hands it out. None was in these rounds. In the crashes
  of real servers whose files are on this branch the step took 565 to 594 ms, in 9 crashes ([one](../../rented-1), [two](../../rented-controls-1), [three](../../metal)).
- `joined-memory-given` has 320 MiB that stay away, and `joined` has 352. I had not expected a difference. The usual start puts the second
  Linux at another address each time. Linux takes memory in whole blocks of 128 MiB, and of a block in which the second Linux woke the rest
  stays away. `steps.txt` names each of these pieces.

## The control: is the newer build slower?

Yes, on these four virtual servers, in a crash after a usual start. The step from the storage server to the network took 737 ms with the build 376e6b61b and 599 ms with the release de53afe1b. These are the
middles of four counted crashes each, so the difference is 138 ms.

The four servers were made anew, one after the other on the same computer: 9,472 MiB, 2 GiB kept, 4 processors, UEFI. Each crashed three times, on processor 1, then 2, then 3, with a usual
restart after each crash. `raise grow` was switched off in the newer build, because the release has none: the test wrote `off` into `/etc/raise/grow`. After the crash that file was empty, and `raise` takes that for
off too, as each `net-*.txt` of that build says. The machine ran on after all 12 crashes, and no round was played again. No connection was listened to, so this control has no silence. The script that
played it is not in this repository.

| Folder | Began, UTC | Load of the computer | Build | First crash, ms (does not count) | Second, ms | Third, ms | `raise-net` waited for its first programs, ms |
|---|---|---|---|---|---|---|---|
| [`release-1`](control/release-1) | 04:39 | 3.71 | the release, de53afe1b | 1,147 | 591 | 607 | no such part |
| [`joined-1`](control/joined-1) | 04:41 | 5.10 | 376e6b61b | 2,299 | 736 | 738 | 1,099 / 330 / 327 |
| [`release-2`](control/release-2) | 04:44 | 8.03 | the release, de53afe1b | 1,221 | 568 | 609 | no such part |
| [`joined-2`](control/joined-2) | 04:46 | 7.74 | 376e6b61b | 2,113 | 728 | 755 | 989 / 318 / 327 |

A small part of that wait lies before the step begins. The release was as fast at a load of 8.03 as at 3.71.

**The rule** was written down at 02:16 and changed at 02:22 UTC, both before the rounds (the times are my word). The first crash of a new server does not count. It is the build when each counted crash of
376e6b61b took longer than each of the release, and the middles are 50 ms or more apart. It is the size of the server when each counted crash of the release took 675 ms or more. Anything else is
undecided. I expected the build, with about 100 ms. The change at 02:22 was from two servers with four crashes each to four servers with three, in turn, so that the hour can be told from the build.

**Where the time goes.** `raise-net` loads two sets of packet programs, one for the machines and one for the ingress node. The release loads them side by side. In the newer build the second set waits
until the first is there. With its own times put together in the older order, the newer build's four counted crashes would have taken 595 to 617 ms in this part of `raise-net`. The release's took 608 to 632, and the newer
build's really took 750 to 774. So the order explains the difference in the counted crashes ([`net_step.py`](../../../tests/rounds/net_step.py) does the sum). Two things it does not show:

- That one change alone did it. The new order came with commit 522f8a2d0, but 1,052 commits lie between the two builds, and I played no round with only this one.
- The whole of the first crash. In the older order the newer build's times would still be 200 to 300 ms longer than the release's there, and I do not know why.

**What it does not cover.** A crash that comes right after another one, with no restart between. There is no control for it. In the rounds of the [restart](../restart) that step took 328 to 360 ms in 8
such crashes of a joined build with the newer order, about as long as in the ten. In the 4 that came right after the first crash of a new server it took 428 to 825 ms, and in the 6 of [`guilty`](../guilty), with three
machines, 312 to 727. I do not know how much of that is the order. And one crash of a joined build took 456 ms after a usual start, less than each crash of the release here. This control does not explain that one.

**On a real server this is not measured, and I cannot calculate it from these files.** The order was changed for servers whose network cards take long to appear. In these virtual servers they were there at once. In the three
crashes of [a rented server](../../rented-1), with an older build, the step with the cards' drivers took 485 to 496 ms. The newer build is made to load its first set during that time. I expect it to save time
there, and only a crash can say how much.

## Count it again

    python3 tests/rounds/net_step.py results/again/first-crash/control

prints each crash of the control, the verdict by the rule, and the sum of `raise-net`'s times in both orders. `net-1.txt` to `net-3.txt` are what `raise-net` and the second Linux wrote down after each crash, `log.txt` is
the log of my test, and `server.txt` has the hashes of the programs that the server had.

`tests/rounds/test_again_first_crash.py` holds the tables against the files. `steps.txt` is what my program in the second Linux wrote down, in ms
since it began. `asks.txt.xz` and `listens.txt.xz` have one line for each answer; the second number is when it came, in ns. The
silence is the longest time between two of them.
