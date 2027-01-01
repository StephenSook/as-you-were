# 10 rounds of two crashes of a real server with the repaired build: all held

During round 5 I logged in to the crashing server by hand once and only read; the plan says I do not; the round counts by the plan's rules.

A row of 100 crashes of this server was lost at its second crash ([`rented-9`](../rented-9/README.md)). Here the same setup was played 10 times with a build that has a repair: a usual start, a crash on any processor under load, and then one on the processor that had crashed before. **10 of 10 rounds are held,** by all three counters. In each held round both machines went on after both crashes, on the same three connections, and the checks of the asked machine's memory found no wrong page. The three counters look at the asked machine alone. That the loaded one went on is the word of one check, from the record of its connection and its disk (`load/word.txt`).

- **Once the stuck interrupt came up, and the build ended it.** It was the second crash of round 9. The one comeback in which I had seen the same signs in Linux' log was lost. This one is held. [What was seen](#the-crash-with-the-stuck-interrupt). It is one crash of 20, and the other nine rounds say nothing about the repair. So it shows that the repair can work, and not how often.
- **The fault that had killed a second Linux in the driver of the network card did not come.** A smaller one stands in the log twice for each crash ("Failed to add generic LLDP Rx filter"), and the driver went on without that filter. The build starts the two ports of the card one after the other again. 20 comebacks without that fault prove nothing: if nothing had changed, 20 in a row without it would still come about every second time.
- **The two ports in turn have a price.** The connection that asks was silent for up to 3,972 ms, and in the trial before for at most 2,173 ms. That trial had an eleventh crash, and it was lost in the driver of the card. [Why the silence is longer](#what-the-ports-in-turn-cost).
- It is a trial and no counted series. The row of rented-9 stays lost.

## The crash with the stuck interrupt

Two interrupts can wait in the processor while a server crashes. The next Linux gets them before it has given any number to a device. It cleans up once, and the second one can stay behind. Then it holds back the network, the serial line and one queue of each drive on that processor. [`rented-9-trials`](../rented-9-trials/README.md) tells how that was found.

Round 9, crash 2, on processor 0, at 05:22:59 UTC. All of this is in `round-9/`:

| Time after the start of the second Linux | What its log says (`timer.txt`) |
|---|---|
| 0.029998 s | "spurious 8259A interrupt: IRQ3" |
| 0.030804 s | "spurious 8259A interrupt: IRQ1" |
| 0.030808 s | "APIC: Stale ISR", with the bit of number 0x31: the second one stayed behind |
| 0.300526 s | my first program: "interrupts of the dead Linux were left in it and are ended now: 0x31 on processor 0" |

- **The same signs were there in the round that showed the cause** ([its console](../rented-9-trials/cause/console-crash-2.txt)): IRQ3, IRQ1, and "Stale ISR" with 0x31 four millionths of a second later. The time between IRQ3 and IRQ1 was another one, 52 ms there and 0.8 ms here. The old timer, IRQ 0, had one tick there and one tick here, and 124 to 126 after every other crash here. Its number is held back by 0x31 too, so that is one more sign.
- **There the network and one queue of a drive stood still for good, and the machines were lost.** Here the network card's port on that processor had 522 interrupts in the first 8 seconds and 1,361 a few seconds later, and the drive's queue 674 and 1,773 (`interrupts.txt`).
- Both machines went on. The connections were silent for 3,899 and 1,930 ms, no line is missing and none came twice.
- **Only the part for processor 0 had something to do.** On the other six processors that were looked at in five of the rounds, nothing was found.

**When it can come, as far as these files show.** A second Linux often starts with one processor only, or with seven, although the server has 12. A few seconds later 11 run. [`waited.py`](waited.py) looks at all 72 crashes of `rented-9`, `rented-9-trials`, `rented-10` and this folder after which a second Linux had to go on, and at which of three messages the next Linux wrote. [`waited.txt`](waited.txt) is what it says:

| The Linux that crashed, and on which processor | Crashes | With a log | "spurious 8259A interrupt: IRQ1" | The same of IRQ3 too | "Stale ISR" |
|---|---|---|---|---|---|
| the usual Linux | 46 | 44 | 0 | 0 | 0 |
| a second Linux that had started with one processor, on processor 0 | 14 | 11 | **11** | 2 | 2 |
| a second Linux that had started with one processor, on another one | 2 | 2 | 0 | 0 | 0 |
| a second Linux that had started with seven processors, on processor 0 | 8 | 8 | 0 | 0 | 0 |
| a second Linux that had started with seven processors, on another one | 2 | 2 | 0 | 0 | 0 |

Both stuck interrupts that a log shows came in one of these five kinds. In none of the 44 logs of a first crash after a usual start is there one.

**How often it comes.** Of the 14 crashes of that kind, 6 were without the whole repair, and 4 of those were lost. Only one of the four shows the stuck interrupt. The other three left no log. The two that were held are from one chain, `rented-9/cause/2`. The other 8 crashes were with the repair, and an interrupt was stuck at 1 of them.

If all four losses came from it, and if the repair does not change how often one comes, 4 of 6 and 1 of 8 should be the same share. Both are assumptions. Then a difference as large, in this direction, comes by chance in about 1 of 16 cases, and in either direction in about 1 of 11. <!-- calculated: Fisher's exact test, one-sided 189/3003 = 0.063, two-sided 0.091 --> I found this kind of crash only afterwards, in the files, so this is a hint and no test. Whether something else is different too I do not know.

An earlier form of this page said "4 of 4" and "1 of 15" here. That count had left out two held crashes of this kind and had seven of another kind in it.

## What the ports in turn cost

| Silence | The trial before, both ports at once, 10 crashes | Here, one port after the other, 20 crashes |
|---|---|---|
| The connection on which the machine speaks by itself: middle, longest | 1,840.5 and 1,956 ms | 2,119.5 and 2,399 ms |
| The connection that asks: middle, longest | 2,038 and 2,173 ms | 3,899 and 3,972 ms |
| The connection of the load: longest, by round | 2,051 to 2,129 ms | 3,883 to 3,933 ms |
| From the stop of the other processors until the network was there, by the server's own count: middle | 1,560 ms | 1,869.5 ms |
| Of that, from the start of the storage server until the network was there: middle | 108 ms | 502.5 ms |
| From the stop of the other processors until the first machine went on, by the same count: middle | 1,590.5 ms | 1,899.5 ms |

- **The machines come back about 0.3 seconds later.** The last three lines of the table do not depend on who asks.
- **The one who asks can feel it much more.** Its silences fall into two groups here: 9 crashes with 1,988 to 2,259 ms, and 11 with 3,899 to 3,972 ms. When no answer comes, its server sends the question again after about 0.29, 0.53, 1.0, 2.0 and 3.9 seconds. The recordings are made at the server that asks. They show each try and each answer, and not which try reached the machine. A likely explanation fits all 20: a try that comes up to about a quarter of a second before the machine is back is still answered, an earlier one is lost, and the next one counts.
- **At 11 of the 20 crashes the connection that asks was silent for more than 3 seconds, and 10 of them were second crashes.** At those 11 the answers had stopped with the first line of the death on the console, and at the others about 0.2 seconds after it. So the clock of the tries had begun earlier, and the try at 2.0 seconds probably came too early. Why it is nearly always the second crash I do not know. It may be that after a first crash the card has one queue, on processor 0, and that is the processor that dies.
- The server and the load were the same. The builds differ in more than the ports: this one also looks at each processor and not at one. And the two trials were hours apart.

## The rounds

All times are UTC on 29 December 2026. "Processors looked at" are those that ran before my first program began: the build looks into the interrupt controller of each. After a crash on the second thread of a core those are seven. An earlier form of the repair had looked at one only.

| Round | Crash | Time | On processor | What came of it | The one who asks heard nothing for | The one who listens | Processors looked at | What the build ended |
|---|---|---|---|---|---|---|---|---|
| 1 | 1 | 04:32:36 | 1 of 12 | held | 2,094 ms | 2,059 ms | 0 | nothing |
| 1 | 2 | 04:34:19 | 0 of 11 | held | 3,945 ms | 2,210 ms | 0 | nothing |
| 2 | 1 | 04:38:33 | 5 of 12 | held | 2,241 ms | 2,240 ms | 0 | nothing |
| 2 | 2 | 04:40:17 | 0 of 11 | held | 3,972 ms | 2,295 ms | 0 | nothing |
| 3 | 1 | 04:44:31 | 7 of 12 | held | 1,988 ms | 1,937 ms | 0-1,6-10 | nothing |
| 3 | 2 | 04:46:15 | 0 of 11 | held | 3,938 ms | 2,040 ms | 0-1,6-10 | nothing |
| 4 | 1 | 04:50:24 | 3 of 12 | held | 2,163 ms | 2,148 ms | 0 | nothing |
| 4 | 2 | 04:52:08 | 0 of 11 | held | 3,960 ms | 2,040 ms | 0 | nothing |
| 5 | 1 | 04:57:06 | 9 of 12 | held | 2,130 ms | 2,175 ms | 0-1,6-10 | nothing |
| 5 | 2 | 04:58:49 | 0 of 11 | held | 3,959 ms | 2,399 ms | 0-1,6-10 | nothing |
| 6 | 1 | 05:02:49 | 11 of 12 | held | 2,259 ms | 2,223 ms | 0-1,6-10 | nothing |
| 6 | 2 | 05:04:33 | 0 of 11 | held | 3,954 ms | 2,129 ms | 0-1,6-10 | nothing |
| 7 | 1 | 05:08:44 | 2 of 12 | held | 3,899 ms | 2,110 ms | 0 | nothing |
| 7 | 2 | 05:10:30 | 0 of 11 | held | 3,943 ms | 2,133 ms | 0 | nothing |
| 8 | 1 | 05:14:37 | 8 of 12 | held | 2,015 ms | 2,018 ms | 0-1,6-10 | nothing |
| 8 | 2 | 05:16:20 | 0 of 11 | held | 3,949 ms | 2,040 ms | 0-1,6-10 | nothing |
| 9 | 1 | 05:21:15 | 4 of 12 | held | 2,081 ms | 2,100 ms | 0 | nothing |
| 9 | 2 | 05:22:59 | 0 of 11 | held | 3,899 ms | 1,930 ms | 0 | 0x31 on processor 0 |
| 10 | 1 | 05:27:31 | 10 of 12 | held | 2,197 ms | 2,249 ms | 0-1,6-10 | nothing |
| 10 | 2 | 05:29:15 | 0 of 11 | held | 3,941 ms | 2,104 ms | 0-1,6-10 | nothing |

- After each crash `checks-116.sh` said that all is so: process 1 and each `virtax-vmm` that it found may run on every processor again, the build had made its look, and nothing stayed. That script does not compare the list of processors with anything. I did that apart from it: for all 20 crashes the list is as long as the number of processors that Linux says it had started. In the kernel's log one port of the card has its last line of the setup ("DCB is enabled") before the other one has its first ("DDP package already present").
- `raise status` said yes again after 16.1 to 17.5 seconds, in the trial before after 16.0 to 16.2. In both the test asks for other things first, for about 6 seconds, and here for the checks as well. On other pages this number is smaller for that reason.
- Linux' own line "Stale ISR" is in the log of round 9, crash 2, and of no other crash. No kernel log here reports a timeout of a drive.
- All three counters ran after each round, before the next one was ordered.
- 50,273 numbers of the load were confirmed in the held rounds, and all are on the disk. At most 612.5 MiB of memory stayed away.
- **Round 5:** during it I logged in to the crashing server by hand once, about 20 seconds before its second crash, and read three lists: ports, machines and disks. I was writing a script for something else and did not think of the round. Nothing was changed. That is by my own note, and no file here shows it. The plan says that I do not do that, and it has no rule that makes a round not held for it.

## What it does not show

- That the repair always works. There was something to end at one crash of 20.
- That the fault of the network card is gone.
- That these machines always go on. With 10 of 10 held the true share could still be 69 of 100. <!-- calculated: Clopper-Pearson, two-sided, 95% -->
- It is one server, one kind of processor and one kernel, and a crash that is ordered. The other way to the interrupt controller that the build has, for processors with x2APIC, is not used on this server.

## Before the first round

- The build, commit `969a6ec05115` (public as `fb0fea232ff3`, the same tree), was installed with its own installer on 29 December, 04:07 to 04:10 UTC. The trial without a crash went through on its first try, at 04:13:10.
- The usual start before round 1 was made twice. After the first one a login of my script was reset. No round had begun and nothing was crashed. No file here shows this, nor the installation and the trial.

## The files

- [`before.md`](before.md), `what.txt`, `programs/` and the first line of [`starts.txt`](starts.txt) were public before the first crash.
- Each round has a folder. `rounds.txt` is what the loop says, `second-count.txt` and `third-count.txt` what the other two counters say, and `word.txt` what comes of the three. `timer.txt`, `checks.txt` and `interrupts.txt` have what was asked first after each crash.
- [`counted.py`](counted.py) was written after the trial, on 29 December 2026. It gives no new verdict: it asks the second counter of the raw files again, reads what the two others said, and [`counted.txt`](counted.txt) has the numbers that other pages name.
- The large files are packed with xz. In all texts a word in brackets stands in the place of a public address or an id of the server.
- In round 7 `load/said.txt` has an error, "Connection refused". That was the first try before the crash, when the machine's port was not open yet. The second try got the one connection that then held.
- For a film the asking server recorded two terminals in each round. They count nothing and are not here.
