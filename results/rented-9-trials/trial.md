# Trial of join-116 on the real server: the case that lost the row of rented-9

Written down at 00:23:25 UTC on 29 December 2026, before its first crash. It is a trial and no counted series. Its page tells every start of it, held or not.

## What is tried

- **The build:** join-116, commit b52297dfcc85f2fe6b214e5b4e4a645f9b4b1e75. SHA-256 of its `release.txt`: f79ecead7521708dc07c60b149535e6c1e3533a59f786f2cc1bc17ff98e47efc. It is join-113 (`16489dd1d84f`, the build of rented-9) with two changes:
  - the word `no_timer_check` on the command line of the second Linux. Without it that Linux stops with a panic before any program of mine runs
  - the first act of its first program: it looks into the interrupt controller of the processor on which it started, ends each interrupt that is still called served there, and writes into the kernel's log after each crash what it found, also when it found nothing
- **The question:** do the machines go on now in the case that was lost each time before?
- **The case:** one usual start of the server, both machines of rented-9 with their load, a crash on any processor, and then a crash on processor 0.

## What is known before

- **This case was lost in 4 of 4 rounds** on 28 December: twice with join-113 (the row and the first chain after it), once with join-115, which had only the word, and once with a build that only looks for the cause.
- That last one showed the cause. The interrupt controller of processor 0 said that interrupt 0x31 is being served, from the first look to the last, although no program served it. As long as that is so, it holds back each interrupt of that class and of the lower ones: the old timer, both network ports, the serial line, and one queue of each drive. Before that server started anew, the build ended interrupt 0x31. In the second after it the one queue of a drive had 5,066 interrupts, and the others came too.
- **How it comes to that,** as the kernel's source and that console together say it: two interrupts, 0x33 and 0x31, waited in the controller while the server crashed. The next Linux got them before it had given any number to a device. It took them for interrupts of the old controller 8259 ("spurious 8259A interrupt: IRQ3", then "IRQ1"), and told only that one that they are over. Linux looks for such leftovers once and ends one. The second came in just then and stayed ("Stale ISR").
- It is not known which devices had these numbers, and not why it is this crash.

## How

1. Ten rounds of that case. Before each one is a usual restart. The processors of the first crashes are 1, 5, 7, 3, 9, 11, 2, 8, 4, 10. The second crash is on processor 0 each time.
2. Both crashes come as in the row: the watchdog of the chipset for 900 seconds, a mark that is heard on the console, the load at work, and then the order.
3. **First after each comeback** the server is asked for `/proc/interrupts`, for the lines of its kernel's log on the timer, the interrupt controller and the drives ("..TIMER", "spurious", "Stale ISR", "Stale IRR", "lapic", "No irq handler", "nvme ... timeout", "completion polled", and the build's own line on "the local APIC"), and 5 seconds later for `/proc/interrupts` once more. After that come the readings of rented-9, with 60 seconds for the look at 8 GiB.
4. `trial.py` is the program. It stands on the unchanged `real.py` of rented-9.

## What counts

- **A round is held** when both of its crashes are whole by the list of rented-9.
- **A drive's order that stood still is a loss,** also when the machines answer: a line of the kernel's log on an order that timed out or was found only by asking.
- **Whether the case came up at all** is told for each round: in the kernel's log of the second comeback stands "Stale ISR" and the build's line with the numbers that it ended, or neither. Only the rounds that have both show that the repair works. If fewer than ten have them, the page says in how many it was, and claims nothing for the others.

## When it ends

- **At the first comeback that is not whole.** Then nothing more is crashed, the console and the logs are kept, and main hears of it at once.
- After ten rounds. A round that broke off before its first crash is started again and told.
- Not after 30 December 2026, 12:00 UTC.

## What it cannot show

- Ten rounds cannot show that it always works. With 10 of 10 held the true share could still be 69 of 100. <!-- calculated: Clopper-Pearson, two-sided, 95% -->
- It is one server, and one case. What the network card did in the test of the cluster is another fault, and this trial does not touch it.
