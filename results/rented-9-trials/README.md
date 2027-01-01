# Trials after the loss of the row of 100: one cause that was seen once, and a repair that these rounds do not show

**These are trials and no counted series.** They come from the loss in [`rented-9`](../rented-9/README.md): on a real server a second crash without a restart in between was lost, when it came on processor 0. Each crash that I ordered for it after that page is told here: 15 crashes in 8 starts of the server, on 28 and 29 December 2026.

- **One cause was seen, once. For the other losses it is a hint.** In one crash of the same setup an interrupt was left unfinished in the server's processor, and it held back the network, the serial line and one queue of each drive for good. In the lost row itself nothing looked into that processor. Later I counted all crashes of the kind at which it was seen: without the whole repair 4 of 6 were lost, and with it the interrupt was stuck at 1 of 8, and the build ended it ([the count](../rented-11/README.md#the-crash-with-the-stuck-interrupt)).
- **The repair is not shown.** Later it was seen to work once, in [`rented-11`](../rented-11/README.md#the-crash-with-the-stuck-interrupt). I wanted to meet that stuck interrupt again, in ten rounds of the same setup with a repaired build. In the first five it did not come up once. So they say nothing about the repair. They show only that the machines went on.
- **By the plan's own rule four of those five were held.** For round 3 the third counter says NOT KNOWN, because of the order of two packets in a recording. Read strictly, the trial should have ended there. It went on, because I ran that counter only afterwards.
- **The sixth round was lost by another fault,** in the driver of the network card. It is Linux's own, and a word of mine may make it more likely. By the plan that ended the trial. Four rounds were not played.

## The cause

Each processor has an interrupt controller of its own. A device that needs something sends it a number. The processor serves that number, and when it is done it says so. Until then the controller holds back that number, its whole group of 16 and all less urgent ones.

As I read it, this is what happened:

1. Two numbers, 0x33 and 0x31, waited in that controller while the server crashed.
2. The next Linux started on the same processor. It got 0x33 before it had given any number to a device.
3. It took 0x33 for a number of an older kind of controller, the 8259, and told only that one that it is done. So for the processor's own controller 0x33 was still being served.
4. Later Linux cleans up once: it ends each number that it finds unfinished. That ended 0x33.
5. In that moment 0x31 came in, and Linux told only the old controller again. Nothing cleaned up after that. So 0x31 stayed, and held back the others.

### How it was seen

A build that only looks for the cause wrote down what the controller held. The console of its second Linux after the second crash is in [`cause/console-crash-2.txt`](cause/console-crash-2.txt), whole from the order to the next start.

- 0.03 seconds after its start Linux says "spurious 8259A interrupt: IRQ3". That is number 0x33. At 0.081773 seconds it says the same of IRQ1, number 0x31. 4 millionths of a second later it says "APIC: Stale ISR", with one bit set: 0x31.
- From the first look at 0.5 seconds until the end the controller of that processor says the same every four seconds: 0x31 is being served, and others wait. One of them is 0x30, the old timer whose ticks the build of rented-9 had waited for.
- One queue of the drive `nvme1` timed out ("QID 10 timeout, completion polled"). It is the one that belongs to processor 0.
- Right before it started the server anew, the build told the controller once that 0x31 is done. In the second before that, only the processor's own timer came. In the second after it the queue of the drive `nvme0` on that processor had 5,066 interrupts and that of `nvme1` had 53, and both network ports, the serial line and the old timer came too.
- Linux's source fits that. While it starts, it ends such a number only at the old controller (`mask_and_ack_8259A`). Later it ends each one that it finds unended once (`apic_check_and_eoi_isr`), and a number that comes in at that moment is left. I read that in the source of Linux 7.0 and did not measure it by itself.

## The trials

The setup is always the same: one usual start of the server, two virtual machines under load, a crash on any processor, and then one on processor 0. Linux gives the number 0 to the processor on which it starts, so that is the one that had crashed before.

| Build | What is new in it | Rounds | What came of them |
|---|---|---|---|
| `16489dd1d84f`, that of rented-9 | | 2, told on that page | both lost: the next second Linux stopped in its own start |
| `b7be05f6d0e3` | the word `no_timer_check`: Linux does not make the test in which it had stopped | 1 | lost: it came up, but its network got nothing. After about a minute it started the server anew |
| `e713605ff50c` | it says what the interrupt controller holds. For finding the cause only | 1 | lost, and it showed why |
| `b52297dfcc85` | that word, and its first program ends each number that is left in the controller, and says so | 6 | 4 held, 1 not known, and the stuck interrupt did not come up. 1 lost by another fault |

### The rounds with `b52297dfcc85`

[The plan](trial.md) was written down before the first crash of it, for ten rounds. It was not public then.

| Round | Crash | Time, UTC | On processor | What came of it | Silence, ms | What was left in the controller | Processors that ran at that look |
|---|---|---|---|---|---|---|---|
| 1 | 1 | 00:26:22 | 1 of 12 | held | 2002 and 1752 | nothing | only 0 |
| 1 | 2 | 00:28:06 | 0 of 11 | held | 2161 and 1837 | nothing (IRQ1 had waited) | only 0 |
| 2 | 1 | 00:32:08 | 5 of 12 | held | 2019 and 1838 | nothing | only 0 |
| 2 | 2 | 00:33:51 | 0 of 11 | held | 2173 and 1911 | nothing (IRQ1 had waited) | only 0 |
| 3 | 1 | 00:37:37 | 7 of 12 | not known by the third counter | 2009 and 1731 | nothing at the one processor that was looked at | 0-1,6-10 |
| 3 | 2 | 00:39:21 | 0 of 11 | not known by the third counter | 2117 and 1956 | nothing at the one processor that was looked at | 0-1,6-10 |
| 4 | 1 | 00:43:16 | 3 of 12 | held | 2022 and 1838 | nothing | only 0 |
| 4 | 2 | 00:45:00 | 0 of 11 | held | 2062 and 1873 | nothing (IRQ1 had waited) | only 0 |
| 5 | 1 | 00:49:07 | 9 of 12 | held | 2008 and 1892 | nothing at the one processor that was looked at | 0-1,6-10 |
| 5 | 2 | 00:50:51 | 0 of 11 | held | 2054 and 1843 | nothing at the one processor that was looked at | 0-1,6-10 |
| 6 | 1 | 00:54:35, the order | 11 of 12 | **lost,** the network card's driver | - | nothing at the one processor that was looked at | 0-1,6-10 |

- **Round 3:** both machines, both connections and the load were in order, by the loop and by the second counter. The third counter reads the packets, and it stops when their clock goes backwards. Two packets of 4,342 have time stamps 65 billionths of a second in the wrong order. With only those two put in order it says HELD. That explains it and does not change the count.
- **Whether an interrupt was stuck** is read from two lines of the kernel's log: Linux' own "Stale ISR", and the build's line on what it ended. Neither came in any of the ten crashes of the first five rounds. At the second crash of each of the five at least one number had waited ("spurious 8259A interrupt" or "No irq handler" in `timer.txt`). Linux was done with it each time, and none stayed.
- **Why this setup was lost four times before and in none of these five I do not know.** Only one of the four, that with the build that looks for the cause, shows a stuck interrupt. The order in which the network ports and the drives come up changes from start to start, and with it which of them sit on processor 0. That is a lead and no more. Later I counted the 72 crashes of the four folders from `rented-9` to `rented-11`: both stuck interrupts that a log shows came after a crash on processor 0 of a second Linux that had started with one processor. Two of these five rounds were not of that kind ([the count](../rented-11/README.md#the-crash-with-the-stuck-interrupt)).
- **"Ready again" took 16.0 to 16.2 seconds** in these ten crashes, and 8.7 to 9.9 seconds in rented-9. The test asks for the interrupts twice here, 5 seconds apart, before it asks the server whether it is ready. So this number is the test's and says nothing about the build.
- **The repair has a gap.** When the crash was on the second thread of a core, seven processors run before my first program begins, although the command line says `maxcpus=1`. I looked at 38 comebacks of two servers of this kind, in `rented-7`, `rented-8`, `rented-9` and here. In 31 of them the log shows which thread it was: one processor ran in each of the 19 on a first thread, and seven in each of the 12 on a second one. In the other 7 the log does not show it, and seven ran. The build looks at the controller of one processor only, the one it happens to run on. It does not say which one that is. So in rounds 3, 5 and 6 it is open whether it looked at the right one. A later build has to look at each.

### The loss in round 6

The second Linux died 0.91 seconds after its start, before any machine went on. Its console, `round-6/console-A.txt`, has an Oops in `ice_flow_rem_entry`, in the driver `ice` of the network card. Then the server started anew by itself, and the asked machine began from its disk. The loaded one was stopped when I looked, which is my own word: no file here shows it.

- **It is the second time.** On 28 December the same fault ended a comeback of this server in [a test of a cluster](https://github.com/StephenSook/as-you-were/blob/887bd85e65525e6d082f3c45ce773c514b6f236e/results/rented-cluster/README.md). The address and the six places in the driver are the same, offset for offset.
- **What the fault is:** when the driver starts a port, it makes four rules. When one of the last three cannot be made, it takes back what it has, and there it removes one entry twice. I read that in its source. Why a rule could not be made is not known.
- **A word of mine may make it more likely.** Since 26 December my second Linux starts both ports of the card at once (`async_probe`, `raise/net/image.sh:96`). By my count the fault came in 2 of 57 starts of a second Linux since then, and in none of the 106 counted crashes of `rented-2`, `rented-3` and `rented-4` before. Each of those crashes had one such start too. It is a weak sign: if the word had nothing to do with it, both faults would still fall among the 57 in about 1 of 8 cases. <!-- calculated: 57*56/(163*162) = 0.12 -->
- **It can hit any crash, also the first one after a usual start.** So the advice to restart a server soon after a crash does not help against it.

## A correction to rented-9

Its page names two things that both lost comebacks had in common. The second one was the place of the next Linux in the memory below 4 GB, 0x70000000. That was no sign of the fault. In rounds 1 and 2 here it was the same, on processor 0 and under the same load, and both were held. And in the round with `b7be05f6d0e3` it lay elsewhere (0x48000000), and that one was lost.

## The files

- `cause/` has the round with the build that looks for the cause, `word-only/` the one with `b7be05f6d0e3`, and `round-1` to `round-6` the trial of `b52297dfcc85`. `cause/console-crash-2.txt` is the part of its console from the second order on.
- `timer.txt` in each has the lines of the kernel's log on the timer, the interrupt controller and the drives, with a line before each crash. `interrupts.txt` has `/proc/interrupts`, twice after each comeback.
- [`trial.md`](trial.md) is the plan of the six rounds, with the time at which it was written down. It was changed at no place after that. It uses my own names: join-113 is `16489dd1d84f`, join-115 is `b7be05f6d0e3`, join-116 is `b52297dfcc85`, and "main" is who decides what is played next.
- `word.txt` says "NOT HELD TO THE END" in rounds 1 to 5 too. That is because these crashes have no number of the public beacon to check, and it is why the counters are named one by one: `rounds.txt` is the loop's, `second-count.txt` that of `tests/hundred/count.py`, `third-count.txt.xz` the third one's.
- The large files are packed with xz. In all texts a word in brackets stands in the place of a public address or an id of the server.
