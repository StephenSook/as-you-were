# 25 crashes of a real server that died in five other ways: 24 held, 1 not

Every crash that I had ordered on a real server before was ordered in the same way: `echo c > /proc/sysrq-trigger`. Servers die in other ways. So here one died in five others, five times each. **24 of 25 rounds are held:** both machines went on, on the same three connections, the checks of the asked machine's memory found no wrong page, and the server was ready for the next crash by itself. **One round of `write` is not held.** My own test stopped it too early, so whether the server was whole is not known. [More on that round](#the-round-that-was-not-held).

When the server's Linux crashes, a second Linux that waits in its memory takes over and runs the virtual machines on. I call that a comeback.

| Way | How the server dies | Held | Silence of the asked machine, shortest to longest round | `raise status` says yes again after |
|---|---|---|---|---|
| `oops` | A program calls the kernel, and the kernel writes to an address that is not there | 5 of 5 | 1,982 to 3,923 ms | 9.1 to 10.1 s |
| `irq` | The kernel finds a mistake of its own in the interrupt of a timer | 5 of 5 | 2,012 to 2,204 ms | 9.0 to 9.2 s |
| `vcpu` | An interrupt takes a processor out of a machine, and the kernel panics in it | 5 of 5 | 2,009 to 2,368 ms | 8.8 to 10.0 s |
| `lockup` | A processor stands still until Linux' own watchdog ends the server | 5 of 5 | 22,405 to 40,528 ms | 8.8 to 9.0 s |
| `write` | The kernel panics right before it gives a write to a drive, with at least 16 others under way | **4 of 5** | 2,045 to 2,183 ms | 8.9 to 9.5 s |

- **`lockup` is a real hang.** One processor stood still for 21.6 to 34.4 seconds, until Linux' own watchdog saw it and ended the server. The connections waited and then went on. Most of the silence there is the watchdog's time. The times of the hang are in the table of the rounds, by the kernel's own clock on the console.
- In the other four ways no connection of the asked machine was silent for more than 3,923 ms. The one of the loaded machine was silent for at most 3,900 ms there, and 40,491 ms in `lockup`.
- In the 24 held rounds the loaded machine had 72,609 numbers confirmed. All of them are on its disk, and none is wrong.
- At most 548 MiB of the server's memory stayed away after a comeback, and `raise status` said within 10.1 seconds that the server is ready for the next one. No second crash was ordered in any round, so that is its word and not a test of it.
- **All 25 died in the way of their series,** the one of round 7 too. No round was started twice, and no round of the beacon was left out.
- The plan expected 5 of 5 in each way, up to 4.5 seconds of silence and 60 in `lockup`, a yes within 13 seconds and at most 612 MiB away. The held rounds are within that.

[The plan](before.md) was public before the first crash. The order of the 25 came from a round of the public beacon drand that was named in it ([`order.txt`](order.txt)).

## The round that was not held

**Round 7, `write-1`.** My loop said 1.7 seconds after the order: "a crash that the callers did not notice: they waited 85 and 101 ms". That was too early, and the fault is in my program:

- It looked one second after the first line of the death. The dying Linux still answered for 446 ms after that line, so the real silence had only begun.
- By the recordings the two connections were silent for 2,029 and 1,818 ms and then went on. The recordings end right after that: two more answers came on the one and six more lines on the other, and none of those that came is missing. The console says of both machines that they go on.
- 562 numbers of the load were confirmed. The loaded machine read all of them from its disk again after the crash.
- **Not known:** whether the server was whole and ready for the next crash, and whether the asked machine's own file has each line. The loop had stopped before it asked.

**So the round counts as not held,** and by the plan it was not made again.

After round 8 I changed that one condition: the loop judges only when each connection has had a silence of 600 ms or more, has ended, or after 20 seconds without one. The change, its reason and how it was tried were public before round 9 ([`before-round-9.md`](before-round-9.md)). A crash without a silence of 600 ms is still a loss. By the new rule round 7 would not have been stopped there. In rounds 1 and 2 the old rule had also judged one of the two connections too early, and that changed nothing.

**So rounds 1 to 8 were judged by the old `five.py`, and rounds 9 to 25 by the new one.** Of the first eight, 7 were held, and of the other 17, all.

## What this does not show

- **Five rounds of a way show little.** 5 of 5 would fit to a true share of 48 of 100 or more. <!-- calculated: Clopper-Pearson, two-sided, 95% --> They can show that a way does not work, and not that it always works.
- **Each crash came after a usual start of the server.** So these rounds do not test the fault that ended the row of [`rented-9`](../rented-9/README.md), a second crash without a restart in between.
- **The fault in the driver of the network card** that is named in the plan can end any comeback of this build. It did not come in these 25. The plan expected about one. With them my count is 2 of 82 starts of a second Linux that started the card in this way. <!-- not a result: 57 in the plan and these 25 --> That does not mean that the fault is gone.
- It is one server, one kind of processor and one kernel. The kernel module that makes the five deaths is mine, because Ubuntu's kernel has its own test drivers switched off.
- Lost power, a reset, a fault of the memory that the hardware reports, and a hang of all processors are not here. After a reset or without power the machines start again from their disks, as with virtax alone.

## Before the first round

- The build of the plan, `16489dd1d84f`, was installed on this server again with its own installer, on 29 December from 01:07 to 01:10 UTC. None of its steps was made by hand.
- The trial without a crash went through on its second start, at 01:20:34 UTC. The first one never began: a script of mine gave the test a time that it does not take. No program of the plan was changed for it.

## Between the rounds

- I saw what was wrong with round 7 when round 8, a `lockup`, was already being prepared, and I let it run.
- After round 8 there was a pause from 02:13 to 02:26 UTC, for the change that is told above.
- After round 9 the server's console was not heard. The login on it was open and sent nothing. I signed a new one, as the plan says, and restarted the server once more before round 10. No file here shows this, nor the two starts of the trial.

## The 25 rounds

All times are UTC on 29 December 2026.

| Round | Name | Crash | What came of it | The two connections of the asked machine were silent for | Yes again after | The hang took |
|---|---|---|---|---|---|---|
| 1 | `irq-1` | 01:41:27 | held | 2,012 and 1,663 ms | 9.2 s | - |
| 2 | `oops-1` | 01:46:01 | held | 2,024 and 2,028 ms | 9.1 s | - |
| 3 | `vcpu-1` | 01:50:28 | held | 2,055 and 1,741 ms | 8.8 s | - |
| 4 | `lockup-1` | 01:55:29 | held | 39,719 and 39,770 ms | 9.0 s | 34.3 s |
| 5 | `irq-2` | 02:00:03 | held | 2,171 and 2,138 ms | 9.0 s | - |
| 6 | `oops-2` | 02:04:26 | held | 2,202 and 2,201 ms | 10.1 s | - |
| 7 | `write-1` | 02:08:17, the order | **not held** | see above | not asked | - |
| 8 | `lockup-2` | 02:11:39 | held | 40,528 and 40,506 ms | 8.8 s | 34.4 s |
| 9 | `write-2` | 02:29:40 | held | 2,045 and 1,767 ms | 8.9 s | - |
| 10 | `write-3` | 02:39:16 | held | 2,078 and 2,048 ms | 9.3 s | - |
| 11 | `vcpu-2` | 02:43:43 | held | 2,348 and 2,368 ms | 9.8 s | - |
| 12 | `vcpu-3` | 02:47:48 | held | 2,009 and 1,843 ms | 9.0 s | - |
| 13 | `oops-3` | 02:52:17 | held | 1,982 and 1,982 ms | 9.1 s | - |
| 14 | `write-4` | 02:56:46 | held | 2,183 and 2,125 ms | 9.3 s | - |
| 15 | `write-5` | 03:01:04 | held | 2,063 and 2,098 ms | 9.5 s | - |
| 16 | `irq-3` | 03:05:40 | held | 2,174 and 2,204 ms | 9.2 s | - |
| 17 | `lockup-3` | 03:11:09 | held | 22,388 and 22,405 ms | 8.8 s | 21.6 s |
| 18 | `lockup-4` | 03:15:54 | held | 39,888 and 39,900 ms | 9.0 s | 34.3 s |
| 19 | `irq-4` | 03:20:00 | held | 2,018 and 1,899 ms | 9.1 s | - |
| 20 | `oops-4` | 03:24:30 | held | 3,923 and 2,125 ms | 9.4 s | - |
| 21 | `lockup-5` | 03:29:53 | held | 38,180 and 38,179 ms | 8.9 s | 34.1 s |
| 22 | `vcpu-4` | 03:34:28 | held | 2,054 and 1,756 ms | 10.0 s | - |
| 23 | `irq-5` | 03:38:59 | held | 2,026 and 1,960 ms | 9.1 s | - |
| 24 | `oops-5` | 03:44:32 | held | 2,026 and 1,794 ms | 9.3 s | - |
| 25 | `vcpu-5` | 03:49:29 | held | 2,013 and 1,904 ms | 8.8 s | - |

Three programs count each round: the loop that asks, `tests/hundred/count.py`, which reads only the raw files, and a third one that was written without sight of the other two. They agree in all 24 held rounds. For round 7 the second one says NOT COUNTED and the third one NOT KNOWN, because the loop had stopped before it wrote all files. All three look at the asked machine alone. That the loaded one went on is the word of one check, from the record of its connection and its disk (`load/word.txt`). **Changed on 30 December 2026, 23:25 UTC:** until then [`counted.py`](counted.py) did not read what the third one says, and [the plan](before.md#what-counts-as-held) asks for all of them. Now it does. No number changed by it, because the third one says "HELD through 1" in all 24.

## The files

- [`before.md`](before.md), `what.txt` and `programs/` were public before the beacon's round. [`before-round-9.md`](before-round-9.md) and `what-from-round-9.txt` have the change after round 8. The program of rounds 1 to 8 is `programs/five-rounds-1-to-8.py`. `order.txt` and the first line of [`starts.txt`](starts.txt) were public before the first crash.
- Each round has a folder. `way.txt` in it is what the console showed of the death, `way-word.txt` says whether it was the way of its series, and `console-A.txt` is the whole console. The large files are packed with xz. In all texts a word in brackets stands in the place of a public address or an id of the server.
- `python3 results/rented-10/counted.py` counts all rounds again from the raw files, and `counted.txt` is what it says.
- In three rounds `load/said.txt` has an error, "Connection refused". That was the first try before the crash, when the machine's port was not open yet. The second try got the one connection that then held.
