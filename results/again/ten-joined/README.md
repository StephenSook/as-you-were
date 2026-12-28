# Ten crashes in a row on virtual servers with a build that was meant to be the next release, and the rows before them

Four rows on 27 December 2026, between 18:27 and 19:07 UTC, each on a virtual server that was made anew for it. **No real server is among them, and nothing here says that a real one is protected again after a crash.**

**The same release was tried on a real server on the same day. The machines went on after each of ten crashes, but the server was not protected again after any of them.** It named two devices of its
processor, and it needs its restart there until that is repaired. Until then its own Linux had only 2,958 MiB of memory, and after at least five of the ten crashes one of its 12 processors was missing. That restart stops the machines on it, unless they are moved first.

All rows here were played with one build. By our own notes it is the release whose `release.txt` has the SHA-256
51b690172b039c68a2e70d94c053f49c5ae3d11e620b2f5af283a8d9bda14ebf, made from the commit 0c6fcfa0f832. That release is not public yet.

[A third row of ten](../beacon/README.md) came on the next day, with a later build and with moments that a public beacon picked.

| Row | The virtual server | Crashes | The machine and both connections | Whole and protected again, on this virtual server | A limit of the plan crossed |
|---|---|---|---|---|---|
| [`three-8960`](three-8960) | 8,960 MiB, 3 GiB kept | 1 of 3 planned | went on | **after 0 of 1. RED** | the row ended there |
| [`three-10240`](three-10240) | 10,240 MiB, 3 GiB kept | 3 | held after 3 of 3 | after 3 of 3 | **yes, one:** crash 1 was silent for 3,657 ms, and the plan had said at most 3,500 |
| [`control`](control) | 8,448 MiB, 1 GiB kept | 2, before the second one the Linux that waits for the next crash was taken out | held after the first, LOST at the second, as it has to be | after the first | none was set |
| [`ten`](ten) | 8,448 MiB, 1 GiB kept | 10 | held after 10 of 10 | after 10 of 10 | **yes, one:** after crash 1 this virtual server was protected again in 11.004 s, and the plan had said within 11 |

- **Held:** the machine's Linux and its program ran on from the same start, both connections stayed open, no line is missing or came twice, no page of the machine's memory was wrong, and the virtual server was protected
  again within 240 s. A silence is no fault as long as the connection that asks has its next line within 180 s, and the one that listens within 240 s.
- **Whole:** at most 768 MiB of the server's memory stay away, each piece with a name, and at most one processor is missing.
- **Kept:** set aside for the memory of machines. Beside it 1 GiB is kept for a small disk, and the Linux that takes over has a place of its own.

The rules are those of [the first ten](../README.md) ([`orders.txt`](../orders.txt)). The limits were our own forecast, written before each row.

**The first crash was slow in all four rows,** not only in the two that crossed a limit: the longer silence of the two connections was 3,139, 3,657, 3,492 and 3,414 ms, in the order of the table. In the first ten,
with an earlier build, it was 1,719 ms. We do not know yet why.

A control of its own asked whether this build is slower than the earlier build 6db2bdf1b in one step: from the start of the storage server until the network is there. Three virtual servers with each
build crashed three times, and the first crash of each was left out by a rule written before. The middle of six was 754.5 ms here and 717.0 ms there. This build was slower by
37.5 ms, and the rule calls it slower only when the middles are 50 ms or more apart and each crash here took longer than each one there. So it is **undecided**: not shown to be slower, and not shown to be faster. The files of that control are not here. Both builds load the network's parts in the order that [another control](../first-crash/README.md#the-control-is-the-newer-build-slower) had found
138 ms slower than the release de53afe1b, so this control cannot show that loss. Against that release we expect this build to be slower in this step on virtual servers.

## The plans, and what came of them

Each text was public before the crashes that it names. The times are GitHub's, from the list of activity of this branch, all on 27 December in UTC. The texts name notes and small programs of ours that are not here.

| Plan | SHA-256 | Public at | What came of it |
|---|---|---|---|
| [`ten-plan.txt`](ten-plan.txt) | 30741988a42a2bb224ac1b3ff81a9df5d079a7d9da7a210b90e84d271493d730 | 18:23:28 | **Red.** The three crashes before the ten ended after the first one: 0 of 3. The machine and both connections went on, but the virtual server was not protected again. It was too small for the 3 GiB that it kept, and our installer had warned of that before the first crash. The ten were not begun. The text says of itself that it was not changed after 18:17:00. Three wordings were, before it was public, and no number |
| [`ten-plan-2.txt`](ten-plan-2.txt) | b44242d4ff01f9d12e9c98e2b4b9b23b84a4143c2c04570b378504a7649b63fb | 18:40:01 | It changed only the size of the server of the three. **The three were 3 of 3: the machine and both connections went on, and this virtual server was whole and protected again after each crash. One limit of the plan was crossed:** crash 1 was silent for 3,657 ms, and the plan had said at most 3,500. So the ten were not begun |
| [`ten-plan-3.txt`](ten-plan-3.txt) | b4aec886ebec3c1aa8ca90ade8058c3ef9cc52bf199c42358808903632c0bdb4 | 18:50:06 | It showed the three with the crossed limit, changed no limit, and said why the ten are played all the same. **The control lost its machine as it has to. The ten were 10 of 10: the machine and both connections went on, and this virtual server was whole and protected again after each crash. One limit of the text was crossed:** after crash 1 this virtual server was protected again in 11.004 s, and the text had said within 11 |

The ten were played although a limit of the three had been crossed. By the second plan they would not have been. We decided that after we had seen the three, and the third text said so before
the ten began.

## Why the first row is red

The virtual server was too small for what it kept. With 3 GiB for machines the second Linux needs 2,080 MiB. We have calculated from the server's own list of its memory (`looks/0.json`) that
after the crash the largest free piece above 4 GiB had 736 MiB and the largest one below 1,327: that is 2,063 together. The next second Linux can have one piece on each side of 4 GiB, so there was no place for it. The server said so: "NOT PROTECTED: nowhere are 2080 MiB free in one piece or two for the next second Linux".

Our installer had said before the first crash that this can happen: "a first crash is protected. After it this server may have no room for the next second Linux until it is restarted: 424 MiB are left beside the kept areas and
the places of two second Linuxes, and from 1280 MiB on there should always be room." We had chosen the size without holding it against that. The servers of the other rows had more room, and there it gave no such note.

## The three on a virtual server of 10,240 MiB

| crash | at, UTC | processor | asks: silence, ms | listens: silence, ms | protected again after, s | processors | stays away, MiB | whole |
|---|---|---|---|---|---|---|---|---|
| 1 | 18:42:37 | 1 of 4 | 3,657 | 3,606 | 10.2 | 3 | 352 | yes |
| 2 | 18:43:42 | 1 of 3 | 1,744 | 1,785 | 6.3 | 3 | 256 | yes |
| 3 | 18:44:54 | 2 of 3 | 1,288 | 1,355 | 5.5 | 3 | 256 | yes |

## The ten on a virtual server of 8,448 MiB

| crash | at, UTC | processor | asks: silence, ms | listens: silence, ms | protected again after, s | processors | stays away, MiB | whole |
|---|---|---|---|---|---|---|---|---|
| 1 | 18:57:43 | 1 of 4 | 3,414 | 3,406 | 11.0 | 3 | 352 | yes |
| 2 | 18:58:33 | 2 of 3 | 1,408 | 1,473 | 6.3 | 3 | 256 | yes |
| 3 | 18:59:40 | 1 of 3 | 1,772 | 1,841 | 7.6 | 3 | 256 | yes |
| 4 | 19:00:41 | 0 of 3 | 1,690 | 1,187 | 5.9 | 3 | 256 | yes |
| 5 | 19:01:49 | 0 of 3 | 1,710 | 1,263 | 5.6 | 3 | 256 | yes |
| 6 | 19:02:38 | 2 of 3 | 1,705 | 1,117 | 5.7 | 3 | 256 | yes |
| 7 | 19:03:40 | 2 of 3 | 1,448 | 1,516 | 5.9 | 3 | 256 | yes |
| 8 | 19:04:51 | 0 of 3 | 1,200 | 1,249 | 5.7 | 3 | 256 | yes |
| 9 | 19:05:53 | 0 of 3 | 1,693 | 1,126 | 5.0 | 3 | 256 | yes |
| 10 | 19:06:49 | 0 of 3 | 1,715 | 1,062 | 5.6 | 3 | 256 | yes |

"Asks" is the connection that asks the machine and waits for its answer, "listens" the one to which the machine speaks by itself.

The machine's Linux and its program started once. None of the 17,103 lines of both connections is missing, and none came twice. In 122 looks no page of the machine's memory was wrong. Three programs counted this,
and all three say that it held: the loop that played the row, and two others from the files alone ([the first ten](../README.md#three-programs-counted) say what they are). The load of the computer was 1.0 to 8.3.

Beside the first ten, with the build 7a78a00dbe, on a virtual server of the same size:

| From the panic, in ms | The first ten: least, middle, most | These ten: least, middle, most |
|---|---|---|
| to an answer of the machine | 1,150, 1,725, 1,789 | 1,159, 1,686, 3,404 |
| to a virtual server that calls itself protected again | 4,938, 5,159, 7,769 | 4,993, 5,786, 11,004 |

The longest times of these ten are all from crash 1. The middle time until this virtual server was protected again is longer too, by 627 ms. The two rows are not alike: the load of the computer under them was 0.4 to 1.6 then and 1.0 to 8.3
now, and one of four processors was missing from crash 3 on then and from crash 1 on now. So this table does not say which build is quicker.

## What this does not show

- A real server. It has devices that a virtual one does not have, and each of them has to be safe before the server may call itself protected again. Two were not, as said above. All that is said here of being protected again holds for virtual servers.
- How often it goes wrong. One row is one start of one virtual server. A fault that comes once in a hundred crashes is most likely not seen here.
- Why a first crash takes longer. [`first-crash`](../first-crash) asks that for earlier builds.

## The files

They are those of [the first ten](../README.md). Beside them: `server.txt` has what our installer said before the row, and the hashes of our programs. `third-count.txt.xz` is the word of the third counting program. `stopped.txt` and
`at-the-loss-*` are there where a row ended early. Left out are two logs of the server and one packed folder from each of `three-8960` and `control`, because they hold more addresses of our test net than the rows show.
`tests/rounds/test_ten_joined.py` holds this page against the files.

    python3 tests/chain/page.py results/again/ten-joined/ten
