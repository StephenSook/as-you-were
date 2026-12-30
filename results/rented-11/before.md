# Plan of ten rounds of two crashes with a repaired build, written down before the first one

This page is a plan. It says nothing about how the crashes end. It is public before the first crash, together with `what.txt`, which has the SHA-256 of the build and of each program, and with the programs themselves in `programs/`.

**What is asked.** The row of 100 crashes of a real server was lost at its second crash ([`results/rented-9`](../rented-9/README.md)). A build with a repair is there now. Does this server keep its machines in the same setup with it?

**It is a trial and no counted series.** Whatever comes of it, the row of rented-9 stays lost.

## The build

Commit 969a6ec051156c0d8bfe14d3482b19eb4f185a34, SHA-256 of its `release.txt` 6753a167ad973368ebf44bce71a041a737b3e9f2afb799915011596063cecbe8. It is the build of rented-9 (`16489dd1d84f`) with three changes:

1. **The second Linux does not make the test of an old timer** in which it had stopped twice (the word `no_timer_check` on its command line).
2. **It ends interrupts that were left unfinished.** The first act of its first program is to look into the interrupt controller of each processor that runs. It ends each interrupt that is still called served there, and writes down what it found, also when it found nothing.
3. **It starts the two ports of the network card one after the other** again. Since 26 December it had started both at once, with the word `async_probe`, because that is faster.

It is installed on the server with its own installer before the first round. After that the trial of rented-9 is made once more, without a crash. No round begins before it has gone through, and the page tells each try.

## The setup, and why it is this one

One usual start of the server, both machines of rented-9 with their load, a crash on any processor, and then a crash on processor 0. Linux gives the number 0 to the processor on which it starts, so that is the one that had crashed before.

- **Before the repair this setup was lost in 4 of 4 rounds,** on 28 December: the row of rented-9, the first chain after it, and two rounds with builds that I tried to find the cause.
- **What was seen in one of them:** an interrupt was left unfinished in the controller of processor 0, and it held back the network, the serial line and one queue of each drive.
- **With an earlier form of the repair I played six rounds** on 29 December, commit b52297dfcc85. In the first five the stuck interrupt did not come up at all. The sixth was lost at its first crash, by a fault in the driver of the network card. So the repair is not shown on a real server yet. These trials get a page of their own.
- **That fault of the driver** ([rented-9](../rented-9/before.md), "What is known before") came in 2 of 57 starts of a second Linux with both ports at once, by my count, and in none of the 106 counted crashes before, with one port after the other. It is a weak sign. The third change is made because of it.

## How

1. **Ten rounds.** Before each one is a usual start of the server. The processors of the first crashes are 1, 5, 7, 3, 9, 11, 2, 8, 4, 10. I chose them, and they are those of the last trial. Five of them (7, 9, 11, 8, 10) are the second thread of a core: after a crash on one of those, seven processors run before my first program begins, and not one. The second crash is on processor 0 each time.
2. **Each crash** comes 5 seconds after the machines are found to work, and not at a drawn moment. The watchdog of the server's chipset is set to 900 seconds before it, and a mark has to be heard on the server's console. Then the server's Linux panics by `echo c > /proc/sysrq-trigger`.
3. **After each comeback** the server is asked first for `/proc/interrupts`, for the lines of its kernel's log on the timer, the interrupt controller and the drives, and for the checks below. 5 seconds later it is asked for `/proc/interrupts` once more. After that come the readings of rented-9, with 60 seconds for the look at 8 GiB. So "ready again" is measured about 6 seconds later here than in rented-9.
4. **The checks** are `checks-116.sh`. It only reads. It says that all is so when
   - the first program of this Linux and each monitor of a machine may run on every processor again
   - the look was made on each processor that ran then, and stands in the kernel's log and in the build's own file
   - an interrupt was ended on processor 0 only, no look failed, and none stayed
5. `trial.py` is the program. It stands on the unchanged `real.py` of rented-9. The loop judges a crash only after each connection has had a silence of at least 600 ms, or has ended, or after 20 seconds, as `five.py` of rented-10 does since its round 9.
6. In rounds 1 to 10 a small program on the server that asks reads `asks.txt` and the recorded console while they are written, and shows them in two terminals that are recorded. It writes nothing that a counter reads and sends nothing to either server. The recording is for a film and counts nothing.

## What counts

**A round is held** when all of this is so:

- **All three counters say so.** They run after each round, before the next one is ordered: the loop, `tests/hundred/count.py`, and the third count of the branch `wip/hundred-third-count` over the raw recordings. When they do not agree, or one says NOT COUNTED or NOT KNOWN, the round is not held, whatever the reason is.
- **Both crashes are whole** by the list "When a crash is whole" of [rented-9](../rented-9/before.md).
- **After each of the two crashes:** `checks-116.sh` ended with 0. The kernel's log shows that one port of the card was through its start before the other one began. No order of a drive stood still.

These are told beside the count:

- **Whether an interrupt was stuck,** for each crash: Linux' own line "Stale ISR", and the build's line on what it ended and on which processor. Only rounds that have both count for the repair. For the others nothing is claimed but that the machines went on.
- **Which processors ran** at the look, and what was found on each.
- **What the ports in turn cost:** the silence of both connections at each crash, beside that of the last trial with the same load, where it was at most 2,173 ms. It ends nothing by itself.

## When it begins, and when it ends

- Before round 1 a line with the time is public in `starts.txt`.
- **At the first round that is not held it ends.** Nothing more is crashed, and none is added. That is so for every reason, also when the fault lies in my programs.
- A round that broke off before its first crash was ordered is started again, at most twice, and the page tells it.
- After ten rounds it is over. The last order is given before 29 December 2026, 20:00 UTC.
- The page comes whatever the result is.

## What it cannot show

- **That the fault of the network card is gone.** Ten rounds are 20 comebacks. If nothing had changed, and the fault still came in 2 of 57, then 20 in a row without it would come about every second time. <!-- calculated: (55/57)^20 = 0.49 -->
- **That the repair works,** when no interrupt is stuck in these rounds.
- **That something always works.** With 10 of 10 held the true share could still be 69 of 100. <!-- calculated: Clopper-Pearson, two-sided, 95% -->
- It is one server, one kind of processor and one kernel. The other way to the interrupt controller that the build has, for processors with x2APIC, is not used on this server.

## The orders and the logins

As in rented-9: the crashes are ordered by the server that asks, over a login with a key of its own, and `gate.py` on the crashing server refuses every order that is not on its list. The list has two orders more here, both only read: the lines of the kernel's log, and the checks. The console is recorded by the server that asks, and a key on my own computer signs its logins, one at a time. While a round runs I do not log in to the crashing server by hand. Between two rounds a script restarts it, checks it and takes the machines of the round before away.

## The next plan

`results/rented-12` will be another plan for this build: the five other ways to die of [`results/rented-10`](../rented-10/before.md), each after a usual start. It begins only when this trial is over.
