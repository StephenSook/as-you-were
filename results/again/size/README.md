# Two crashes in a row on two small servers

Two plays on virtual servers on 26 December 2026, with the build 6db2bdf1b0. Each was played once, and neither is part of a
series.

Each server kept a region of 2 GiB and a disk of 1 GiB, and set aside 1,952 MiB for the second Linux, in two pieces as the
installer chose them for that server: one above 4 GiB and one below. Two machines of 512 MiB ran on it, one of them with two
open connections, as in [the ten](../README.md). Two panics were ordered in a row, with no restart between them, and then the
server was restarted in the usual way.

**The server with 8,960 MiB was protected again after each of its two crashes. The one with 7,680 MiB was not protected again
after its first crash, until it was restarted.** In both servers both machines went on, and no line of the two connections was
missing or came twice.

| Folder | Began, UTC | The server | The second Linux, MiB above and below 4 GiB | Crashes | The machine and both connections | Protected again |
|---|---|---|---|---|---|---|
| [`8960-mib`](8960-mib) | 21:53 | 8,960 MiB, 4 processors | 1,696 and 256 | 2 | held | after 2 of 2 crashes, and after the restart |
| [`7680-mib`](7680-mib) | 21:29 | 7,680 MiB, 4 processors | 1,248 and 704 | 1 | held | after 0 of 1 crashes, and after the restart |

On the server with 7,680 MiB the second crash was not ordered, because the server did not call itself protected in the 240 s
after the first one. It said why: "nowhere are 1952 MiB free in one piece or two for the next second Linux".

## The crashes of the server with 8,960 MiB

| Crash | At, UTC | Processor | asks: silence, ms | listens: silence, ms | protected again after, s | processors | stays away, MiB | named, MiB |
|---|---|---|---|---|---|---|---|---|
| 1 | 21:55:04 | 2 of 4 | 1,244 | 1,280 | 7.3 | 3 | 352 | 351 |
| 2 | 21:56:10 | 1 of 3 | 2,114 | 2,162 | 7.6 | 3 | 256 | 255 |

"Stays away" is counted from the memory that each Linux had, by address. "Named" is what `raise grow` wrote down with a reason.

## What raise grow did after each crash

In milliseconds from the start of `raise grow` in the second Linux.

| Server | Crash | The Linux that woke has, MiB | A place for the next second Linux found | The next second Linux loaded |
|---|---|---|---|---|
| 8,960 MiB | 1 | 3,334 | 1,007 | 2,685 |
| 8,960 MiB | 2 | 3,176 | 853 | 2,029 |
| 7,680 MiB | 1 | 4,102 | none | none |

The next second Linux needs its own place in what the dead Linux leaves. All of it but a low part has to be whole blocks of
128 MiB, and the low part has to lie below 4 GiB. `docs/LIMITS.md` says why some of those blocks stay away.

## What this does not show

- These are two plays on virtual servers with SeaBIOS, and no real server was tried at these sizes.
- At each start Linux puts itself at another place in memory, so another start of a server of the same size can find a place, or
  not find one, where these did not.
- The panics were ordered, and the machines were small.

The build 6db2bdf1b0 was a trial of a joined tree and was not published in that form. The two files that look for the place of
the next second Linux, `raise/first/src/grow.rs` and `raise/arm/src/grow.rs`, are the same in it as in commit cacfb9306c.

## Files

Each folder has what `tests/chain/chain.sh` wrote, and what the test collected from the server:

| File | What is in it |
|---|---|
| `ready.txt` | the installation and the server's start. One line with the server's address is taken out |
| `server-before.txt` | the line that Linux was started with, the hashes of our programs, and where the place of the second Linux was |
| `server-status-before.txt`, `server-status-after.txt`, `server-status-restarted.txt` | what `raise status` said before the crashes, after them and after the restart |
| `server-place-after.txt` | where the place of the next second Linux was after the crashes |
| `rounds.jsonl`, `second-linux.txt.xz` | each crash, and what the second Linux said after it (only `8960-mib`) |
| `stopped.txt`, `at-the-loss-A-raise.txt` | why the play ended, and what the second Linux said then (only `7680-mib`) |
| `second-count.txt` | the two connections, counted again by `tests/hundred/count.py` |

Taken out of both consoles: one word, the name of an application in Ubuntu's own list of AppArmor profiles. `(name)` stands there
now.

`tests/rounds/test_small_servers.py` holds this page against the files.
