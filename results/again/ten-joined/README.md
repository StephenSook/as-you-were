# Ten crashes in a row on the next release, on virtual servers, and the rows before them

Four rows on 27 December 2026, between 18:27 and 19:07 UTC, each on a virtual server that was made anew for it. **No real server is among them, and nothing here says that a real one is protected
again after a crash.** All were played with one build, the release whose `release.txt` has the SHA-256
51b690172b039c68a2e70d94c053f49c5ae3d11e620b2f5af283a8d9bda14ebf, made from the commit 0c6fcfa0f832. That release is not public yet.

| Row | The virtual server | Crashes | The machine and both connections | Whole and protected again, on this virtual server | A limit of the plan crossed |
|---|---|---|---|---|---|
| [`three-8960`](three-8960) | 8,960 MiB, 3 GiB kept | 1 of 3 planned | went on | **after 0 of 1. RED** | the row ended there |
| [`three-10240`](three-10240) | 10,240 MiB, 3 GiB kept | 3 | held after 3 of 3 | after 3 of 3 | **yes, one:** crash 1 was silent for 3,657 ms, and the plan had said at most 3,500 |
| [`control`](control) | 8,448 MiB, 1 GiB kept | 2, before the second one the next second Linux was taken out | held after the first, LOST at the second, as it has to be | after the first | none was set |
| [`ten`](ten) | 8,448 MiB, 1 GiB kept | 10 | held after 10 of 10 | after 10 of 10 | **yes, one:** after crash 1 this virtual server was protected again in 11.004 s, and the plan had said within 11 |

"Held" and "whole" mean what they mean for [the first ten](../README.md), and the rules are the same ([`orders.txt`](../orders.txt)). By these rules a long silence is no fault. The limits were our own forecast, written
before each row. Both that were crossed were at the first crash of a new virtual server, and we do not know why it took longer there than we had said. A control of its own, with its rule
written before, asked whether this release is slower in the step to the network than an earlier build, 6db2bdf1b. It came out undecided: not shown to be slower, and not shown to be faster.

## The plans, and what came of them

Each text was public before the crashes that it names. The times are GitHub's, from the list of activity of this branch: 18:23:28, 18:40:01 and 18:50:06 UTC.

| Plan | SHA-256 | What came of it |
|---|---|---|
| [`ten-plan.txt`](ten-plan.txt) | 30741988a42a2bb224ac1b3ff81a9df5d079a7d9da7a210b90e84d271493d730 | **Red.** The three crashes before the ten ended after the first one: 0 of 3. The machine and both connections went on, but the virtual server was not protected again. It was too small for the 3 GiB that it kept, and our installer had warned of that before the first crash. The ten were not begun |
| [`ten-plan-2.txt`](ten-plan-2.txt) | b44242d4ff01f9d12e9c98e2b4b9b23b84a4143c2c04570b378504a7649b63fb | It changed only the size of the server of the three. **The three were 3 of 3: the machine and both connections went on, and this virtual server was whole and protected again after each crash. One limit of the plan was crossed:** crash 1 was silent for 3,657 ms, and the plan had said at most 3,500. So the ten were not begun |
| [`ten-plan-3.txt`](ten-plan-3.txt) | b4aec886ebec3c1aa8ca90ade8058c3ef9cc52bf199c42358808903632c0bdb4 | It showed the three with the crossed limit, changed no limit, and said why the ten are played all the same. **The control lost its machine as it has to. The ten were 10 of 10: the machine and both connections went on, and this virtual server was whole and protected again after each crash. One limit of the text was crossed:** after crash 1 this virtual server was protected again in 11.004 s, and the text had said within 11 |

The ten were played although a limit of the three had been crossed. By the second plan they would not have been. We decided that after we had seen the three, and the third text said so before
the ten began.

## Why the first row is red

The virtual server was too small for what it kept. With 3 GiB for machines the second Linux needs 2,080 MiB. After the crash the largest free piece above 4 GiB had 736 MiB and the largest one below 1,327: that is 2,063 together. The
next second Linux can have one piece on each side of 4 GiB, so there was no place for it. The server said so: "NOT PROTECTED: nowhere are 2080 MiB free in one piece or two for the next second Linux".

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

The machine's Linux and its program started once. None of the 17,103 lines of both connections is missing, and none came twice. In 122 looks no page of the machine's memory was wrong. Three programs counted this
from the files, and all three say that it held ([the first ten](../README.md#three-programs-counted) say what they are). The load of the computer was 1.0 to 8.3.

Beside the first ten, with the build 7a78a00dbe, on a virtual server of the same size:

| From the panic, in ms | The first ten: least, middle, most | These ten: least, middle, most |
|---|---|---|
| to an answer of the machine | 1,150, 1,725, 1,789 | 1,159, 1,686, 3,404 |
| to a virtual server that calls itself protected again | 4,938, 5,159, 7,769 | 4,993, 5,786, 11,004 |

The longest times of these ten are all from crash 1.

## What this does not show

- A real server. It has devices that a virtual one does not have, and each of them has to be safe before the server may call itself protected again. All that is said here of being protected again holds for virtual servers.
- How often it goes wrong. One row is one start of one virtual server. A fault that comes once in a hundred crashes is most likely not seen here.
- Why a first crash takes longer. [`first-crash`](../first-crash) asks that for earlier builds.

## The files

They are those of [the first ten](../README.md). Beside them: `server.txt` has what our installer said before the row, and the hashes of our programs. `third-count.txt.xz` is the word of the third counting program. `stopped.txt` and
`at-the-loss-*` are there where a row ended early. Left out are two logs of the server and one packed folder from each of `three-8960` and `control`, because they hold addresses of our test net.
`tests/rounds/test_ten_joined.py` holds this page against the files.

    python3 tests/chain/page.py results/again/ten-joined/ten
