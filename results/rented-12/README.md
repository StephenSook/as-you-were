# 25 crashes of a real server in five other ways, with the build that is handed in: 23 held, 2 not

Every crash of the counted row was ordered in the same way: `echo c > /proc/sysrq-trigger`. Servers die in other ways. So here one died in five others, five times each, with the build that is handed in: commit 969a6ec05115 of my lab, public as fb0fea232ff3, the same tree. **23 of 25 rounds are held, and 2 not: rounds 13 and 14.** Both are rounds of `lockup`, a hang. The asked machine and its connections went on in them too, by two of my three counters. The three look at that machine alone. That the loaded one went on is the word of one check, from the record of its connection and its disk (`load/word.txt`). In each of them one connection was silent for about a minute. The third counter says that it does not know, and by the plan such a round is not held. [What happened there](#what-was-not-held). In the held ones both machines went on, on the same three connections, and the checks of the asked machine's memory found no wrong page.

When the server's Linux crashes, a second Linux that waits in its memory takes over and runs the virtual machines on. I call that a comeback.

| Way | How the server dies | Held | Longest silence of a connection of the asked machine, over every round | First yes of `raise status` after, over every round |
|---|---|---|---|---|
| `oops` | A program calls the kernel, and the kernel writes to an address that is not there | 5 of 5 | 2,022 to 3,957 ms | 9.1 to 10.1 s |
| `irq` | The kernel finds a mistake of its own in the interrupt of a timer | 5 of 5 | 2,018 to 2,528 ms | 9.2 to 10.2 s |
| `vcpu` | An interrupt takes a processor out of a machine, and the kernel panics in it | 5 of 5 | 2,013 to 2,517 ms | 9.0 to 9.3 s |
| `lockup` | A processor stands still until Linux' own watchdog ends the server | **3 of 5** | 37,470 to 61,962 ms (held rounds: 37,470 to 39,498 ms) | 9.4 to 32.9 s (held rounds: 9.4 to 10.2 s) |
| `write` | The kernel panics right before it gives a write to a drive, with at least 16 others under way | 5 of 5 | 2,123 to 3,964 ms | 9.2 to 9.6 s |

- **`lockup` is a real hang.** One processor stood still for 29.3 to 34.3 seconds, until Linux' own watchdog saw it and ended the server. In four of the five hangs the asked machine itself stood still nearly all that time, and in round 13 it ran on. The connections waited and then went on. In the 2 rounds that are not held one connection was silent for 60.6 and 62.0 seconds. The plan had expected up to 60.
- In the 23 held rounds the loaded machine had 66,322 numbers confirmed. All of them are on its disk, and none is wrong.
- **The plan expected 5 of 5 in each way. In `lockup` it was 3.** All 25 died in the way of their series. No round was left out, none broke off, and none was started twice.
- At most 548.5 MiB of the server's memory stayed away after a comeback, and the first yes of `raise status`, that the server is ready for the next one, came after at most 32.9 seconds. The test asks only when both connections are back, so the server may have been ready earlier. No second crash was ordered in any round, so that yes is its word and not a test of it.

[The plan](before.md) was public before the first crash. The order of the 25 came from a round of the public beacon drand that was named in it ([`order.txt`](order.txt)).

## What was not held

**Rounds 13 and 14, `lockup-2` and `lockup-3`, are not held.** The third counter says NOT KNOWN for both, and by the plan that is enough. The loop and the second counter say HELD, and `way.sh` wrote "HELD, THIS WAY".

| Round | The loop, the second counter, the load | The third counter | Silence of the connection that asks | Of the one that listens |
|---|---|---|---|---|
| 13, `lockup-2` | held | NOT KNOWN listens unexplained uptime jump | 2.3 s | 60.6 s |
| 14, `lockup-3` | held | NOT KNOWN listens unexplained uptime jump | 62.0 s | 35.4 s |

### What a client felt

**In both rounds one connection was silent for about a minute, although the server was back after 36 to 39 seconds.** Silent means here and in all tables: no new line of the program came. Packets may still have come. The 60.6 and 62.0 seconds are more than the 60 that the plan had expected at most. The times here count from the begin of the hang, and [`held-back.txt`](held-back.txt) has them all:

- **Round 13, the listening connection.** The machine sent the same 222 bytes seven times during the hang, from 0.3 to 30.7 seconds. Each time they arrived and were acknowledged here at once, and the machine did not act on it. In the same 33 seconds the other connection had 394 packets from the machine. So it seems that one direction of one connection was dead: the way into the server that hung.
- **Round 14, the asking connection.** The caller sent its question again seven times during the hang of 29.3 seconds, from 0.3 to 15.8, and once more at 31.2, right after it. None was acknowledged. The next one, at 61.9 seconds, was answered.
- **After the comeback both waited longer than they had to.** The machine was heard again on the other connection after 38.5 and 36.0 seconds. TCP doubles its wait before each new try, so the next ones came only after 60.9 and 61.9 seconds. In round 13 it was the machine's own TCP that waited, in round 14 the caller's.
- **The first yes of `raise status`** came after 28.8 and 32.9 seconds, and the plan had expected 13. The test asks only when both connections are back, so the server may have been protected again earlier.

### Why the third counter does not know

Each spoken line has the machine's own clock in it. When the machine stands still, that clock goes on, so there is a step between two lines. The third counter calls a step a jump when more than a second of it is not explained. It takes one explanation: it had waited for the line right before the step.

| Round | Lines that came more than 1 s late | The step of the machine's clock | How long the counter had waited for the line before it | It says |
|---|---|---|---|---|
| 8, 19, 24 | 1 each | 37.2, 39.2, 37.1 s | 37.5, 39.5, 37.5 s | HELD |
| 13 | 573, lines 602 to 1174 | 1.9 s, between lines 959 and 960 | 0.0 s, they came 0.053 ms apart | NOT KNOWN |
| 14 | 6, lines 608 to 613 | 34.6 s, between lines 613 and 614 | 0.0 s, they came 0.059 ms apart | NOT KNOWN |

In rounds 13 and 14 the late lines came all together. The counter had waited only for the first of them, and the step stands further on. From the first line to the last the two clocks measured the same time, to within 5 ms over more than 200 seconds.

**A second reading, made afterwards.** [`third-held-back.diff.txt`](third-held-back.diff.txt) gives the third counter two more lines, so that every late line explains a step by as much as it was late. With it both rounds say HELD, and the other 23 say what they said before ([`third-held-back.txt`](third-held-back.txt)). I planted four clock jumps in copies of rounds, and it found all four. **It has a blind place:** among late lines it does not name a jump that is not much longer than they were late. Planted there, one of 20 seconds was missed and one of 30 was named. When the whole machine's clock jumps by those 20 seconds, the other connection shows it, because that one has no such allowance. [`planted-steps.txt`](planted-steps.txt) has all of these, and `planted-steps.py` makes the copies again. **The second reading changes no verdict here.** The rounds stay not held.

### Which processor hung seems to decide it: a hint and no proof

In [`rented-10`](../rented-10/README.md) and here ten processors hung:

| Processor that hung | Round, with its console | The one that asks was silent | The one that listens | Apart by |
|---|---|---|---|---|
| 0 | [`lockup-2`](lockup-2/way.txt) | 2,268 ms | 60,631 ms | 58.4 s |
| 1 | [`lockup-3`](lockup-3/way.txt) | 61,962 ms | 35,422 ms | 26.5 s |
| 6 | [`rented-10/lockup-2`](../rented-10/lockup-2/way.txt) | 40,528 ms | 40,506 ms | 22 ms |
| 6 | [`rented-10/lockup-5`](../rented-10/lockup-5/way.txt) | 38,180 ms | 38,179 ms | 1 ms |
| 7 | [`lockup-5`](lockup-5/way.txt) | 37,493 ms | 37,523 ms | 30 ms |
| 9 | [`lockup-1`](lockup-1/way.txt) | 37,413 ms | 37,470 ms | 57 ms |
| 9 | [`rented-10/lockup-3`](../rented-10/lockup-3/way.txt) | 22,388 ms | 22,405 ms | 17 ms |
| 11 | [`lockup-4`](lockup-4/way.txt) | 39,442 ms | 39,498 ms | 56 ms |
| 11 | [`rented-10/lockup-1`](../rented-10/lockup-1/way.txt) | 39,719 ms | 39,770 ms | 51 ms |
| 11 | [`rented-10/lockup-4`](../rented-10/lockup-4/way.txt) | 39,888 ms | 39,900 ms | 12 ms |

- On processors 6 to 11 both connections were silent for the same time, to within 0.1 seconds, eight of eight. On 0 and 1 one of them was silent for 58.4 and 26.5 seconds longer.
- In round 14 the kernel itself said, 6.0 seconds after processor 1 had hung: "NETDEV WATCHDOG: CPU: 3: transmit queue 1 timed out 5397 ms", and then "tx_timeout recovery level 1, txqueue 1" (`lockup-3/console-A.txt`). So the card's transmit queue 1 stood still in that hang. No console of the nine other hangs has such a line.
- In rounds 8, 19 and 24 the machine acknowledged a repeated question during the hang, and in round 14 it never did.

After the last round I looked at the server once by hand, at 08:35 UTC, in its usual Linux, and only read ([`queues.txt`](queues.txt)). The network card has three queues for each port. Queue 0 may run only on processor 0, queue 1 only on 1 and queue 2 only on 2. The card's table has 2,048 places for connections and gives each queue about a third of them. That fits: when such a processor hangs, nothing on its queue gets on. But it was another start of the server, the table does not say which connection went where, and which queue a connection had in rounds 13 and 14 is in no file. I found nothing in my program or in virtax that sets these queues.

## The silence is longer than with the build before

[`rented-10`](../rented-10/README.md) is the same series with the build before this one. This build starts the two ports of the network card one after the other, because with both at once the card's driver had failed twice in 82 starts. The kernel's logs show one after the other in all 25 comebacks here. With this build the middle silences are longer. The ports in turn are a possible cause, and the build has two more changes ([the plan of `rented-11`](../rented-11/before.md) names all three). The table is without `lockup`, where the watchdog's time covers it.

| Silence, middle and longest | The build before, 19 crashes | This build, 20 crashes |
|---|---|---|
| The connection that asks | 2,054 and 3,923 ms | 2,197 and 3,964 ms |
| The connection on which the machine speaks by itself | 1,982 and 2,368 ms | 2,251 and 2,517 ms |

- 2 of the 20 silences of the asking connection were longer than 3 seconds here, and 1 of 19 there. [`rented-11`](../rented-11/README.md#what-the-ports-in-turn-cost) tells why that happens.
- The connection of the loaded machine was silent for at most 3,982 ms here, and for at most 39,425 ms in `lockup`. In round 13 it was silent for 38.4 seconds, while the asked machine still answered.

## Where the plan and the programs differ

An outside reading of the public files found these while the rounds ran. No program was changed for them.

- **The third counter is not in the word of `way.sh`,** although the plan says that all three decide. My script ran it after each round. [`third-counter.md`](third-counter.md) was written after round 13, was public while round 17 was played, and shows that script. It made a difference in `lockup-2` and `lockup-3`.
- **The last moment for an order** is 31 December in `five.py` and 29 December in the plan. `way.sh` was given the plan's.
- **`vcpu`:** the plan writes `<IRQ>` before the panic, and `five.py` does not look at the order. In all rounds here it was the module's line, then the panic, then `<IRQ>`, because the kernel prints that in the panic's own trace.
- **`raise status` has to say yes within 240 seconds,** but the loop would have taken a later yes too. The latest first yes here came after 32.9 seconds.
- **`write`:** `five.py` takes any number of other writes, and the module itself asks for at least 16. It was 16 to 32 here.
- **An order that does not arrive** is told apart from a module that was not loaded only by a guess of `five.py`. No round needed it.
- **The recordings for the film** do not show the line of the death in `oops` and `irq`, because `show.py` looks only for "Kernel panic" and for the lines of `raise`. `console-A.txt` has it.
- The plan's sentence that all rounds so far had only the usual ordered crash was out of date when it was written: `rented-10` had these five ways before.

## What this does not show

- **Five rounds of a way show little.** 5 of 5 would fit to a true share of 48 of 100 or more. <!-- calculated: Clopper-Pearson, two-sided, 95% --> They can show that a way does not work, and not that it always works.
- **Each crash came after a usual start of the server.** So these rounds do not test the fault that ended the row of [`rented-9`](../rented-9/README.md), a second crash without a restart in between.
- **They say nothing on the repair of that fault.** The build looked into the interrupt controllers after each crash, in 12 of the 25 rounds into those of seven processors and in the others into that of processor 0. It found nothing to end in any of them, and Linux' own line "Stale ISR" is in no log.
- **The fault in the driver of the network card did not come.** If nothing had changed, 25 comebacks without it would still come about every second time. <!-- calculated: (80/82)^25 = 0.54 -->
- It is one server, one kind of processor and one kernel. The kernel module that makes the five deaths is mine, because Ubuntu's kernel has its own test drivers switched off.
- Lost power, a reset, a fault of the memory that the hardware reports, and a hang of all processors are not here. After a reset or without power the machines start again from their disks, as with virtax alone.

## Before and between the rounds

- The build was still installed from [`rented-11`](../rented-11/README.md). Between that trial and these rounds the server had the two crashes of [the film take](../film-take/README.md).
- The trial without a crash went through on its first try, at 06:13:55 UTC.
- Before rounds 8 and 19 the server's console was not heard. The login on it was open and sent nothing. My script signed a new one, as the plan says, and the round began after that. The two rounds were not started twice for it.
- The note on the third counter was written after round 13, because of the outside reading, and was public while round 17 was played. No program was changed between the rounds.
- I fetched the raw files of rounds 13 and 14 between rounds 17 and 18, from the server that asks. I did not log in to the crashing server by hand during the rounds.
- After round 25 the server was started once more in the usual way, and I made the one look at its card that is told above.
- No file here shows these things, apart from the note and the look.

## The 25 rounds

All times are UTC on 29 December 2026. A crash has the time at which the first line that names it was heard, and what came after it counts from there. In `lockup` that is 2.5 to 4.2 seconds after the panic, because the dying Linux first writes its long text to the slow console.

| Round | Name | Crash | What came of it | The word of `way.sh` | The third counter | The two connections of the asked machine were silent for | First yes after | The hang took |
|---|---|---|---|---|---|---|---|---|
| 1 | `write-1` | 06:33:53 | held | HELD | HELD through 1 | 2,439 and 2,374 ms | 9.5 s | - |
| 2 | `write-2` | 06:38:21 | held | HELD | HELD through 1 | 2,178 and 2,253 ms | 9.5 s | - |
| 3 | `vcpu-1` | 06:43:12 | held | HELD | HELD through 1 | 2,006 and 2,086 ms | 9.0 s | - |
| 4 | `oops-1` | 06:48:17 | held | HELD | HELD through 1 | 2,390 and 2,346 ms | 9.3 s | - |
| 5 | `vcpu-2` | 06:52:46 | held | HELD | HELD through 1 | 2,013 and 1,923 ms | 9.0 s | - |
| 6 | `write-3` | 06:58:04 | held | HELD | HELD through 1 | 2,244 and 2,257 ms | 9.3 s | - |
| 7 | `vcpu-3` | 07:02:59 | held | HELD | HELD through 1 | 2,299 and 2,287 ms | 9.3 s | - |
| 8 | `lockup-1` | 07:09:08 | held | HELD | HELD through 1 | 37,413 and 37,470 ms | 10.2 s | 32.1 s |
| 9 | `write-4` | 07:14:19 | held | HELD | HELD through 1 | 3,964 and 2,378 ms | 9.6 s | - |
| 10 | `oops-2` | 07:19:52 | held | HELD | HELD through 1 | 2,022 and 1,911 ms | 9.1 s | - |
| 11 | `irq-1` | 07:24:42 | held | HELD | HELD through 1 | 2,139 and 2,179 ms | 9.2 s | - |
| 12 | `oops-3` | 07:28:59 | held | HELD | HELD through 1 | 3,957 and 2,249 ms | 10.1 s | - |
| 13 | `lockup-2` | 07:34:31 | **not held** | HELD | NOT KNOWN listens unexplained uptime jump | 2,268 and 60,631 ms | 28.8 s | 33.4 s |
| 14 | `lockup-3` | 07:40:03 | **not held** | HELD | NOT KNOWN listens unexplained uptime jump | 61,962 and 35,422 ms | 32.9 s | 29.3 s |
| 15 | `irq-2` | 07:45:21 | held | HELD | HELD through 1 | 2,528 and 2,482 ms | 10.2 s | - |
| 16 | `irq-3` | 07:49:33 | held | HELD | HELD through 1 | 2,018 and 1,953 ms | 10.0 s | - |
| 17 | `oops-4` | 07:54:23 | held | HELD | HELD through 1 | 2,153 and 2,110 ms | 9.7 s | - |
| 18 | `vcpu-4` | 07:58:36 | held | HELD | HELD through 1 | 2,164 and 2,517 ms | 9.2 s | - |
| 19 | `lockup-4` | 08:04:27 | held | HELD | HELD through 1 | 39,442 and 39,498 ms | 10.2 s | 34.3 s |
| 20 | `write-5` | 08:09:02 | held | HELD | HELD through 1 | 2,123 and 2,094 ms | 9.2 s | - |
| 21 | `irq-4` | 08:14:01 | held | HELD | HELD through 1 | 2,216 and 2,230 ms | 9.3 s | - |
| 22 | `vcpu-5` | 08:18:02 | held | HELD | HELD through 1 | 2,438 and 2,461 ms | 9.3 s | - |
| 23 | `irq-5` | 08:22:31 | held | HELD | HELD through 1 | 2,108 and 2,190 ms | 9.3 s | - |
| 24 | `lockup-5` | 08:27:23 | held | HELD | HELD through 1 | 37,493 and 37,523 ms | 9.4 s | 31.4 s |
| 25 | `oops-5` | 08:31:40 | held | HELD | HELD through 1 | 2,321 and 2,386 ms | 9.7 s | - |

Three programs counted each round before the next one was ordered: the loop that asks, `tests/hundred/count.py`, which reads only the raw files, and a third one that was written without sight of the other two. The word of `way.sh` has the first two in it. A round is held when the third one says so too.

## The files

- [`before.md`](before.md), `what.txt` and `programs/` were public before the beacon's round. `order.txt` and the first line of [`starts.txt`](starts.txt) were public before the first crash.
- Each round has a folder. `way.txt` in it is what the console showed of the death, `way-word.txt` says whether it was the way of its series, and `console-A.txt` is the whole console. The large files are packed with xz. In all texts a word in brackets stands in the place of a public address or an id of the server.
- `python3 results/rented-12/counted.py` counts all rounds again from the raw files, and `counted.txt` is what it says.
