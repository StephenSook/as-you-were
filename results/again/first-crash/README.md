# Why is the second Linux slow after some crashes?

Three rounds on 27 December 2026, each with one crash of a virtual server that was made anew for it. They were played one after the other
on the same computer. They are controls and no counted series, and no real server is among them.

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
2 GiB, and the crash came on processor 3. `server.txt` in each folder has that, and the hashes of the programs that the server had. The
switch of QEMU is in none of the files of its round: that it was set is our word.

**What came.** The three numbers are on the sides of 0.5 and 0.45 s where we had expected them. The release was slow too, so what we joined
is not needed for that. Whether it adds something is open, see below. With the memory taken before, the step took a quarter of the time of
the round `joined`, and the machine was silent for half as long.

## What this shows, and what it does not

- It points to memory that is touched for the first time as a part of the silence. It does not prove it. It is one round of each kind, the
  round with the memory given was played last, and the computer had other work, which was not the same in the three.
- **The newer build may still be a little slower in this step.** In the [rounds of the restart](../restart), after a usual start, it took the
  release 549 to 645 ms in 5 crashes, and another joined build 675 to 761 ms in 13 crashes and 456 ms in one. Those servers differed
  in more than the build: 8,448 MiB with 1 GiB kept, and 9,472 MiB with 2 GiB kept. Which of them it is was not tried.
- It is not true of each first crash. In the ten the step took 373 ms at the first crash and 276 to 373 ms at the later ones, and in the
  [control](../control) and the [trial](../trial) before them 399 and 337 ms at the first. The load of the computer was 0.4 to 1.6 in
  the ten, and 4.6 to 7.1 when these three began.
- It is not true of first crashes alone. On servers of [other sizes](../shapes), beside much other work, the second crash was slow too, and
  on one server the third. The load alone does not tell the slow ones from the fast ones there.
- We read off that this switch makes QEMU take all of a server's memory at its start ([`memory-given.txt`](memory-given.txt)). We did
  not read it off for the server of the round itself.
- On a real server Linux has the memory itself, and nothing outside hands it out. None was in these rounds. In the published crashes
  of real servers the step took 565 to 594 ms, in 9 crashes ([one](../../rented-1), [two](../../rented-controls-1), [three](../../metal)).
- `joined-memory-given` has 320 MiB that stay away, and `joined` has 352. We had not expected a difference. The usual start puts the second
  Linux at another address each time, and memory stays away in whole blocks of 128 MiB.

## Count it again

`tests/rounds/test_first_crash.py` holds the table against the files. `steps.txt` is what our program in the second Linux wrote down, in ms
since it began. `asks.txt.xz` and `listens.txt.xz` have one line for each answer; the second number is when it came, in ns. The
silence is the longest time between two of them.
