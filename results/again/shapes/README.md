# Other servers: 32 GiB, 66 GiB, and one without a machine

Trials on virtual servers on 26 December 2026, after the ten. None of them is counted in a series, and each was played once.
In all but the last a machine with two open connections ran on the server, as in the ten.

| Folder | Began, UTC | The server | Build | Crashes | The machine and both connections | Whole again |
|---|---|---|---|---|---|---|
| [`32-gib`](32-gib) | 16:38 | 32 GiB, 6 cores with 2 threads | 7a78a00dbe | 3 | held in all | 3 of 3 |
| [`66-gib-before`](66-gib-before) | 16:43 | 66 GiB, 4 processors | 7a78a00dbe | 2 | held in all | 0 of 2, WRONG |
| [`66-gib`](66-gib) | 17:19 | 66 GiB, 4 processors | 01c288f367 | 2 | held in all | 0 of 2, WRONG |
| [`66-gib-eight`](66-gib-eight) | 17:24 | 66 GiB, 4 processors | 01c288f367 | 8 | held in all | 0 of 8, WRONG |
| [`without-a-machine`](without-a-machine) | 16:42 | 8,448 MiB, 4 processors, no machine on it | 7a78a00dbe | 2 | none was there; both crashes are written down for no machine, and the server was protected again after both | not judged |

Whole means the same as for the ten: at most 768 MiB of the server's memory stay away, and at most one processor is missing. **By that
rule each crash of a server with 66 GiB is WRONG.** The rule was not changed after the rounds.

| Folder | Crash | asks: silence, ms | listens: silence, ms | protected again after, s | processors | stays away, MiB | named, MiB | by the rule |
|---|---|---|---|---|---|---|---|---|
| `32-gib` | 1 | 2,690 | 2,663 | 10.1 | 11 | 352 | 351 | right |
| `32-gib` | 2 | 3,390 | 2,567 | 11.2 | 11 | 256 | 255 | right |
| `32-gib` | 3 | 1,726 | 1,364 | 6.8 | 11 | 256 | 255 | right |
| `66-gib-before` | 1 | 6,881 | 3,866 | 10.0 | 3 | 1,760 | 1,759 | WRONG |
| `66-gib-before` | 2 | 3,247 | 3,272 | 11.8 | 3 | 1,536 | 1,279 | WRONG |
| `66-gib` | 1 | 6,800 | 4,643 | 11.5 | 3 | 1,760 | 1,759 | WRONG |
| `66-gib` | 2 | 3,755 | 3,526 | 13.7 | 3 | 1,536 | 1,535 | WRONG |
| `66-gib-eight` | 1 | 3,424 | 3,298 | 8.9 | 3 | 1,760 | 1,759 | WRONG |
| `66-gib-eight` | 2 | 3,082 | 3,140 | 14.2 | 3 | 1,536 | 1,535 | WRONG |
| `66-gib-eight` | 3 | 3,757 | 3,757 | 13.0 | 3 | 1,536 | 1,535 | WRONG |
| `66-gib-eight` | 4 | 1,710 | 1,604 | 6.8 | 3 | 1,664 | 1,663 | WRONG |
| `66-gib-eight` | 5 | 1,696 | 1,518 | 7.8 | 3 | 1,664 | 1,663 | WRONG |
| `66-gib-eight` | 6 | 1,319 | 1,293 | 5.6 | 3 | 1,664 | 1,663 | WRONG |
| `66-gib-eight` | 7 | 1,473 | 1,446 | 7.0 | 3 | 1,664 | 1,663 | WRONG |
| `66-gib-eight` | 8 | 1,763 | 1,360 | 5.9 | 3 | 1,664 | 1,663 | WRONG |

"Stays away" is counted from the memory that each Linux had, by address. "Named" is what `raise grow` wrote down with a reason.
The computer under the servers built other programs at the same time: its load at a crash was between 4 and 87, as `rounds.jsonl` says.
We did not look for what made some of the waits longer than in the ten.

## Why more stays away on a large server

Linux takes memory in whole blocks. Up to 64 GiB a block has 128 MiB, above that 2 GiB on a real server. A block in which the second
Linux itself woke stays away as a whole. From the second crash on that is 1,536 to 1,664 MiB of 66 GiB here, until the next restart of
the server.

The 128 MiB between the two numbers: every other Linux of the row had its place below 64 GiB and took memory in small blocks. Such a one
does not look at a free block that only an earlier Linux left.

## The fault that these rounds showed

After the second crash of `66-gib-before` 1,536 MiB stayed away and only 1,279 were named. The low part of the next second Linux, 256 MiB
below 4 GiB, had been taken off the wrong record. The memory in which the dead Linux had its own low part was then in no record, so no
later Linux could take it again. The two rounds after the repair, build 01c288f367, name all of it to within 1 MiB.
That build has the name of a commit that was made anew before it was public, with other words in its message. Commit 7c759548ee has the
same files (tree af1ddd08e4).

What the fault would have led to is calculated by the program itself, over the memory of this server and with the blocks that every
other Linux of the row had: also with the old code each of a hundred crashes in a row leaves a place for the next second Linux. So on
this server it was the record that was wrong. With the repair the calculation gives what the row of eight shows, 1,664 MiB from the
fourth crash on, and that does not grow in a hundred crashes
(`raise/first/src/grow.rs::in_blocks_of_2_gib_a_low_piece_is_free_again_after_the_linux_that_woke_in_it`).

## What this does not show

- No server had that much memory. QEMU told it that it has 32 or 66 GiB, and the computer under it gave only what the server touched: at
  most 9.6 GB for the one with 32 GiB, and 11.2 GB for those with 66. That computer has 62 GiB.
- The servers with 66 GiB were told that they are no virtual ones, because Linux takes blocks of 2 GiB only then.
- Servers with more than 66 GiB were not tried.
- The panics were ordered, and the machine is a small one.

Taken out of the consoles: one word, the name of an application in Ubuntu's own list of AppArmor profiles. `(name)` stands there now.

    python3 tests/hundred/count.py results/again/shapes/66-gib-eight
    python3 tests/chain/row_page.py results/again/shapes/66-gib-eight

The first counts the two connections again, the second makes the tables of one folder. `tests/rounds/test_chain_shapes.py` holds this
page against the files.
