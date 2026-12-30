# A row of 100 crashes of a real server was lost at its second crash

Added on 29 December 2026: after this page was written I showed one cause that such a loss can have. [`left-interrupt`](../left-interrupt/README.md) has it, and its repair in a later build. Whether it cost this row is not known. [`rented-11`](../rented-11/README.md) is the trial of that build in the same setup, and it is the one that I hand in now. Nothing below this line has changed.

**This row was lost.** [The plan](before.md) was 100 crashes in a row under load, with no restart in between, with the build that I wanted to hand in. The first crash was held. At the second one the next second Linux stopped in its own start, and both machines were lost. By the plan that ends the row, and it is not made again.

When the server's Linux crashes, a second Linux that waits in its memory takes over and runs the virtual machines on. I call that a comeback. Without a restart each comeback also has to put the next second Linux in place. The second Linux of crash 1 worked. The one that it had put in place for crash 2 failed.

The longest silence at the held crash was 2.0 seconds. No number of that crash went over what the plan expected: 9.9 seconds until it was ready again, 548 MiB of memory away, 11 of 12 processors.

## What happened

All times are UTC on 28 December 2026. The build is commit `16489dd1d84f`.

- **20:53:14:** the row began, 14 seconds after the time in [`starts.txt`](starts.txt).
- **20:54:08, crash 1, on processor 1 of 12: held.** The two connections of the asked machine were silent for 2.0 and 1.9 seconds. After 9.9 seconds the server said that it is protected again. In 8 looks at 8 GiB of its memory no byte was wrong.
- **20:56:19, crash 2, on processor 0 of 11: lost.** The beacon's number was 11, and with 11 processors left that means processor 0. The next second Linux began and stopped by itself 0.041 seconds after its start. Its console says why:

      Kernel panic - not syncing: timer doesn't work through Interrupt-remapped IO-APIC

- The server then started anew by itself, in the usual way. The asked machine began anew from its disk, and all three connections were gone. When I looked some minutes later, the loaded machine was stopped. That is my own word: no file here shows it. Whether its 4,033 confirmed numbers are on its disk was not looked at.
- 20:58:26: the program wrote LOST. The second counter (`second-count.txt`) and the third one (`third-count.txt.xz`) say LOST too.

Each round of the beacon that was named was used. While the row ran I did not log in to the server by hand.

It is not the fault of the network card that the plan had named before. It is a new one, and the plan does not name it.

## What this panic is

Early in its start Linux tests whether the ticks of one old timer reach the processor through the IO-APIC, the part that passes on interrupts. It waits about 10 thousandths of a second for five ticks. If they do not come and the IOMMU remaps interrupts, it stops with this panic.

- In the comebacks of real servers before this one that I have a log of, the test took 5 thousandths of a second each time, so no tick was missing: 16 comebacks in rented-7 and rented-8, 54 in `results/metal`, and those that were held here. <!-- not a result: measured in the kernel's logs by the time from "..TIMER" to the next line -->
- In five more in `results/metal/orders-under-way` I cannot read that time, because other lines came in between: "No irq handler for 0.34". Interrupts that the dead Linux had ordered from its drives reached the next one in the middle of this test. All five passed it.
- The two panics came 0.0414 and 0.0416 seconds after the start. That fits to a whole wait of 10 without the five ticks. The consoles do not show when the test began.
- **I do not know why they did not come.** The second Linux stopped before any program of mine ran in it. That does not clear my build: it had put this Linux in place, and it chose where in the memory, and with which words on its command line it starts.

## Ten more crashes, not counted, to find the cause

**These ten go beyond the plan.** It says that after a loss nothing more is ordered. I ordered ten more, because I wanted to find the cause, and nothing was public about them before. They change nothing in the result: the row stays lost.

It was the same server, build, machines and load. [`cause/cause.py`](cause/cause.py) is the program. I chose the processors, and the wait was 5 seconds and not drawn.

| Chain | Crash | Order, UTC | On processor | What came of it |
|---|---|---|---|---|
| first | 1 | 21:04:27 | 5 of 12 | held |
| first | 2 | 21:06:06 | 0 of 11 | **lost** |
| second | 1 | 21:09:41 | 5 of 12 | held |
| second | 2 | 21:11:20 | 7 of 11 | held |
| second | 3 | 21:13:01 | 9 of 11 | held |
| second | 4 | 21:14:41 | 0 of 11 | held |
| second | 5 | 21:16:17 | 3 of 11 | held |
| second | 6 | 21:17:58 | 0 of 11 | held |
| second | 7 | 21:19:34 | 2 of 11 | held |
| second | 8 | 21:21:09 | 0 of 11 | held |

- The first chain lost its second crash with the same panic, 0.042 seconds after the start of the next second Linux. The server started anew, and the second chain began.
- For the second chain I put another processor second. So the crash that had failed twice was not tried a third time, and this chain does not show that the fault is gone. Its eight crashes were held, with no restart in between. No line of the asked machine is missing, all 24,769 confirmed numbers of the loaded one are on its disk and right, and the server was whole after each crash.
- With this load the second crash after a usual start was lost in 2 of 3.
- `word.txt` of the second chain says "NOT HELD TO THE END". That is only because these crashes have no number of the beacon to check.

What the two lost ones have in common, as a lead and no more:

- Each was the second crash after a usual start, and it was ordered on processor 0. Linux gives the number 0 to the processor on which it starts. So it was the processor that had crashed before. The three later crashes on processor 0 were held.
- Both times the next second Linux had the 256 MiB that it needs below 4 GB at the address 0x70000000. In the second chain they lay elsewhere.
- **But crash 2 of [rented-8](../rented-8/README.md) was the same in all of this, and it was held.** That row had only the asked machine and no load. In rented-7 and rented-8 seven good comebacks in all had that address. So these signs alone are not enough for the fault.

## The control that has to fail

The same test with virtax 0.1.19 alone, as its makers publish it. My build was taken off with its own `remove.sh`, and the server was restarted. **In 3 of 3 both machines were lost,** as they have to be. One setting was made by hand, as the plan says: `kernel.panic = 10`, so that the server starts again by itself.

| Crash | Order, UTC | On processor | What came of it |
|---|---|---|---|
| 1 | 21:36:04 | 3 of 12 | both machines and their three connections lost |
| 2 | 21:39:45 | 8 of 12 | both machines and their three connections lost |
| 3 | 21:43:13 | 8 of 12 | both machines and their three connections lost |

The plan puts the control after the row. It was made after the ten crashes above, because they needed the build that was still installed.

## What this means

- **On a real server a second crash without a restart in between can be lost.** So restart a server soon after a crash. That restart ends the machines on it too, but at a time that you choose.
- The page of [the eight crashes](../rented-8/README.md) of this same server stays right: 8 of 8. That row had less load. It did not show this.
- Two crashes give no share. The row says that it can go wrong, and not how often.

## The files

- [`before.md`](before.md), `what.txt`, `programs/` and the first line of `starts.txt` were public before the first crash.
- `row/` has the lost row, `cause/1` and `cause/2` the two chains, and `plain-1` to `plain-3` the control. `console-A.txt` in each is the server's console. What the plan calls `after-<n>-card.txt` and so on is one file for all crashes here, `after-card.txt`, with a line before each crash. The large files are packed with xz. In all texts a word in brackets stands in the place of a public address or an id of the server.
- `python3 tests/hundred/count.py results/rented-9/row` counts again from the raw files alone.
