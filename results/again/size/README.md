# Two crashes in a row on small servers

Three plays on virtual servers on 26 and 27 December 2026. Each was played once, and none is part of a series.

Each server kept a region of 2 GiB and a disk of 1 GiB, and set aside 1,952 MiB for the second Linux, in two pieces as the
installer chose them for that server: one above 4 GiB and one below. A machine of 512 MiB with two open
connections ran on it, as in [the ten](../README.md), and on the first and the third server a second machine beside it. Two
panics were ordered in a row, with no restart between them, and then these two servers were restarted in the usual way.

**The servers with 8,960 and 8,448 MiB were protected again after each of their two crashes. The one with 7,680 MiB was not
protected again after its first crash, until it was restarted.** On all three each machine went on, and no line of the two
connections was missing or came twice.

| Folder | Build | Began, UTC | The server | The second Linux, MiB above and below 4 GiB | Crashes | The machine and both connections | Protected again |
|---|---|---|---|---|---|---|---|
| [`8960-mib`](8960-mib) | 6db2bdf1b0 | 26 December, 21:53 | 8,960 MiB, 4 processors | 1,696 and 256 | 2 | held | after 2 of 2 crashes, and after the restart |
| [`8448-mib`](8448-mib) | cacfb9306c, `raise` of 376e6b61b1 | 27 December, 00:28 | 8,448 MiB, 4 processors | 1,568 and 384 | 2 | held | after 2 of 2 crashes, and no restart was tried |
| [`7680-mib`](7680-mib) | 6db2bdf1b0 | 26 December, 21:29 | 7,680 MiB, 4 processors | 1,248 and 704 | 1 | held | after 0 of 1 crashes, and after the restart |

On the server with 7,680 MiB the second crash was not ordered, because the server did not call itself protected in the 240 s
after the first one. It said why: "nowhere are 1952 MiB free in one piece or two for the next second Linux".

## The crashes after which a server was protected again

| Server | Crash | At, UTC | Processor | asks: silence, ms | listens: silence, ms | protected again after, s | processors | stays away, MiB | named, MiB |
|---|---|---|---|---|---|---|---|---|---|
| `8960-mib` | 1 | 21:55:04 | 2 of 4 | 1,244 | 1,280 | 7.3 | 3 | 352 | 351 |
| `8960-mib` | 2 | 21:56:10 | 1 of 3 | 2,114 | 2,162 | 7.6 | 3 | 256 | 255 |
| `8448-mib` | 1 | 00:30:23 | 3 of 4 | 3,033 | 3,064 | 8.9 | 3 | 352 | 351 |
| `8448-mib` | 2 | 00:31:35 | 1 of 3 | 1,757 | 1,107 | 6.5 | 3 | 256 | 255 |

"Stays away" is counted from the memory that each Linux had, by address. "Named" is what `raise grow` wrote down with a reason.

Before the round on 8,448 MiB we had written down that the server would be protected again after 5 to 8 s each time. After the
first crash it took 8.9 s.

## What raise grow did after each crash

In milliseconds from the start of `raise grow` in the second Linux.

| Server | Crash | The Linux that woke has, MiB | A place for the next second Linux found | The next second Linux loaded | Its place, MiB above and below 4 GiB |
|---|---|---|---|---|---|
| `8960-mib` | 1 | 3,334 | 1,007 | 2,685 | 1,536 and 512 |
| `8960-mib` | 2 | 3,176 | 853 | 2,029 | 2,048 and 256 |
| `8448-mib` | 1 | 2,822 | 899 | 2,205 | 1,152 and 896 |
| `8448-mib` | 2 | 2,664 | 788 | 2,025 | 2,048 and 256 |
| `7680-mib` | 1 | 4,102 | none | none | none |

The next second Linux needs its own place in what the dead Linux leaves. All of it but a low part has to be whole blocks of
128 MiB, and the low part has to lie below 4 GiB. `docs/LIMITS.md` says why some of those blocks stay away.

## What this does not show

- These are three plays on virtual servers with SeaBIOS, and no real server was tried at these sizes.
- At each start Linux puts itself at another place in memory, so another start of a server of the same size can find a place, or
  not find one, where these did not.
- The panics were ordered, and the machines were small.

The builds 6db2bdf1b0 and cacfb9306c were trials of joined trees and were not published in that form. The two files that look for
the place of the next second Linux, `raise/first/src/grow.rs` and `raise/arm/src/grow.rs`, are the same in both. Commit 376e6b61b1
changes the first of them: where whole blocks are short, the low part may take free pieces beside them. On the server with
8,448 MiB both places were found in the ways that were there before, so that change was not needed there.

## Files

Each folder has what `tests/chain/chain.sh` wrote, and what the test collected from the server:

| File | What is in it |
|---|---|
| `ready.txt` | the installation and the server's start. One line with the server's address is taken out |
| `server-before.txt` | the line that Linux was started with, the hashes of our programs, and where the place of the second Linux was |
| `server-status-before.txt`, `server-status-after.txt`, `server-status-restarted.txt` | what `raise status` said before the crashes, after them and after the restart |
| `server-place-after.txt` | where the place of the next second Linux was after the crashes |
| `server-before.txt`, `server-after.txt` | only in `8448-mib`: what `raise status` and the server said before the crashes, with the hashes of all programs, and after them. It has none of the four other `server-` files above |
| `rounds.jsonl`, `second-linux.txt.xz` | each crash, and what the second Linux said after it (not in `7680-mib`) |
| `stopped.txt`, `at-the-loss-A-raise.txt` | why the play ended, and what the second Linux said then (only `7680-mib`) |
| `second-count.txt` | the two connections, counted again by `tests/hundred/count.py` |

Taken out of all consoles: one word, the name of an application in Ubuntu's own list of AppArmor profiles. `(name)` stands there
now.

`tests/rounds/test_small_servers.py` holds this page against the files.
