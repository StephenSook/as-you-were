# A hundred crashes under one machine: one start and two connections

One virtax machine ran on two virtual servers. The Linux of the server under it panicked, our second Linux ran it on, virtax moved
it to the other server, and then that one panicked. That was played 100 times, one after the other. A caller outside held two
connections to the machine from before the first crash until after the last.

**All 100 rounds held.** The machine's Linux and its program started once. Both connections stayed open and were never opened again.
None of their 285,079 lines is missing, and none came twice. No page of the 80 MiB that the machine looks at was wrong, in 2,023 looks.

![Two bars for each of 100 crashes, how long no line came on the connection that asks and on the one that listens. The longest are at crash 2.](../../docs/pictures/hundred.svg)

This is build 56b716047fa7d9220ab708bf66078172541d99a5, and the result stands for that build.

[`orders.txt`](orders.txt) is the plan: the number, the seed, each round's server, processor and time, and what counts as held. It was
public at 23:42:55 UTC on 25 December 2026. The first panic came at 02:05:59 UTC on 26 December and the last at 04:53:02. All that was
planned was played, nothing was played again, and the programs were not changed in between.

## Three programs counted

The connection that asks sends a number, gets a line, and sends the next one 50 ms later. The one that listens says nothing and gets a
line every 100 ms. How long each was without a line at the 100 panics, in ms, as least, middle and most:

| | asks: lines | asks: silence | listens: lines | listens: silence | says |
|---|---|---|---|---|---|
| the loop that played the rounds | 188,079 | 1,439, 1,750, 2,937 | 97,000 | 1,449, 1,637, 3,057 | held |
| the second counter, from the raw files alone | 188,079 | 1,439, 1,750, 2,937 | 97,000 | 1,449, 1,637, 3,057 | held |
| the third counter, written without sight of the other two | 188,079 | 1,439, 1,750, 2,937 | 97,000 | 1,449, 1,637, 3,057 | held through 100 |

They agree to the millisecond. The third counter was finished and public before the first crash. It is on the branch
`wip/hundred-third-count`, and [`third-count.txt`](hundred-1/third-count.txt.xz) is all that it said. The third count also compares two
clocks. Nothing on this page rests on that.

The longest silence of a connection that no panic touches was 374 ms on the one that asks and 455 ms on the one that listens.
In 565,418 packets of the first and 194,028 of the second the machine sent 3 and 10 packets a second time. No packet's head is
missing in what was written down.

## What came before the series

In the same start of the four servers, and as the plan says:

| | the machine | asks | listens |
|---|---|---|---|
| [without our second Linux](hundred-1-control-second), one crash | started anew | lost | lost |
| [with it, but without the list of the network's state](hundred-1-control-network), one crash | went on | held, after 6,666 ms | lost |
| [a trial of two rounds without a crash](hundred-1-trial) | went on | held | held |

## The rounds

100 rounds: 50 times A, 50 times B. Of the panics 49 on processor 0 and 51 on processor 1.

| The longest time without a line, in ms | least | middle | 95 of 100 | most |
|---|---|---|---|---|
| the panic, the connection that asks | 1,439 | 1,750 | 1,835 | 2,937 |
| the panic, the one that listens | 1,449 | 1,637 | 1,845 | 3,057 |
| the move, the connection that asks | 176 | 275 | 340 | 374 |
| the move, the one that listens | 228 | 320 | 373 | 429 |
| the restart, the connection that asks | 54 | 56 | 67 | 86 |
| the restart, the one that listens | 103 | 105 | 108 | 135 |

| The steps of a round one after the other, in ms | least | middle | 95 of 100 | most |
|---|---|---|---|---|
| from the panic to an answer of the machine | 1,466 | 1,737 | 1,814 | 2,938 |
| until virtax's worker runs and the cluster has the server again | 1,980 | 3,048 | 3,699 | 3,803 |
| the loop's own looking: 3 s, a look at the memory, two questions | 3,702 | 6,409 | 8,322 | 8,743 |
| the move to the other server | 811 | 1,238 | 1,260 | 1,278 |
| a look at the empty server, and its restart in the usual way | 13,187 | 13,914 | 14,446 | 19,245 |
| until the server calls itself protected again | 1,960 | 2,028 | 12,042 | 12,154 |

| From the panic, in ms | least | middle | 95 of 100 | most |
|---|---|---|---|---|
| to the end of the move | 8,834 | 12,039 | 14,123 | 15,282 |
| to a server that is protected again | 24,355 | 28,941 | 39,127 | 41,510 |

Of the time from the panic to the end of the move the loop's own looking is 37 to 63 of 100 parts, the middle 50.

The machine's Linux was up for 10,142 s at the end of the last round. Its last numbers there: 188,078 and 96,999.

The load of the computer was 0.1 to 1.6 at the crashes. The latest crash came 0.0 s after its time. The move was asked for more than once in 0 rounds.

A second Linux with the machine used 757 to 841 of its 1,768 MiB. Free on the servers' drives after the first round and after the last, in MiB: A 36,045 and 35,338, B 36,010 and 35,484.

The folders of the drives that grew by 1 MiB or more from the first look at a second Linux to the last:

| Held, in MiB | A, first | A, last | B, first | B, last |
|---|---|---|---|---|
| `/var/log` | 128 | 703 | 74 | 703 |
| `/var/log/journal` | 120 | 652 | 68 | 652 |
| `/var/cache` | 45 | 45 | 21 | 29 |
| files of the journal | 22 | 104 | 14 | 104 |

## What this does not show

- Both servers are virtual, and they are on one computer. No real server is in this result.
- Between two panics there is always a planned move of virtax. The machine never sits through two panics of one server without a move
  and a restart between them.
- The rounds are alike: one small machine, two connections, and a crash by `sysrq` on one of two processors. 100 of 100 rounds
  that held do not say that every one would. By the rule 1 - 0.05^(1/100), up to 3.0 of 100 such crashes may still fail.
- The waits are shown and not promised. About half of the time from a panic to the end of the move is the loop's own looking.
- The loop took more files from the servers than are here: their journals and lists of what was kept, taken while it waited for a
  fault. They hold names of that installation and are left out. No counter reads them.

## Count it again

    python3 tests/hundred/count.py results/hundred/hundred-1
    python3 tests/hundred/page.py results/hundred/hundred-1

The first gives [`second-count.txt`](hundred-1/second-count.txt), the second the tables above. `tests/hundred/test_played.py` does both
and holds each round against the plan.

A browser can count it too, without any of this. The page `count/` of [the website](../../site/README.md#the-page-that-counts) loads the lines
of both connections and the times of the panics, counts them there, and lets its visitor spoil one.

| In [`hundred-1`](hundred-1) | What it is |
|---|---|
| `asks.txt.xz`, `listens.txt.xz` | each line that came, with the caller's clock before and after |
| `asks.pcap.xz`, `listens.pcap.xz` | the heads of the packets of each connection |
| `numbers.txt.xz` | the machine's own file: each line, written there before it was sent |
| `console-A.txt`, `console-B.txt` | what the two servers said, with their 100 panics. One word was taken out, the name of an application in Ubuntu's own list of AppArmor profiles, because our check of what goes into this repository refuses it |
| `panics.txt` | when each panic was, between two readings of the caller's clock |
| `rounds.jsonl`, `rounds.txt` | each round and the time of each of its steps |
| `second-linux.txt.xz` | what the second Linux held of its memory in each round |
| `own-count.txt`, `second-count.txt`, `third-count.txt.xz` | what the three programs said |
| `facts.txt` | the three numbers that other pages name, from `page.py` with the word `facts` |
| `meta.json` | the programs on the servers by their SHA-256, the seed, and the two connections |
