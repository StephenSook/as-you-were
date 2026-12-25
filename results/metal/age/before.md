# The age of machines, a trial. Written before it starts

**Question.** In all rounds so far the machines were seconds or minutes old when their server crashed. What becomes of machines that have worked for hours? And does anything of ours fill up or grow while they work?

**What is played.** Release 00354d0e3 as it is installed on server-a (its own Linux, protected, 8 GiB kept region, 2 GiB kept disk). Four machines, left alone:

| Machine | Processors, memory | Work |
|---|---|---|
| store-1 | 1, 512 MiB | SQLite with synchronous=FULL: 10 small transactions a second, each waits for the disk. The table keeps 20,000 rows of 1,000 random bytes. Every 5 minutes all rows are read and checked against their sums |
| store-2 | 2, 512 MiB | the same |
| memory | 2, 1,536 MiB | two programs go through 300 MiB each, page after page: a page must hold what was written last, then it gets something new |
| talk | 1, 512 MiB | answers only |

20 connections from server-b and 12 from the other computer stay open the whole time and ask once a second. Each answer has a beat (10 ms), both clocks of the machine, what is done, and what was found wrong.

The crash comes when the next build is named, or after about six hours, whatever is first. No number of this counts for a round of the product.

**What I expect.**

1. After the crash every machine goes on: all connections stay open, beat, clocks and "done" never go back, "wrong" stays 0. A committed transaction whose number a caller has read is in the table afterwards.
2. The standstill is as with young machines: 1.9 to 2.0 s in the machine, up to 3.4 s for a caller. The pause to write down the processors does not get longer with age. It may be a little longer than with one machine, because 2,560 MiB more pages of the kept region are in use.
3. The kept disk (/keep) does not grow with time. It holds a few files for each machine, whose size comes from the machine's size: about 32 MiB for one machine now, so 60 to 140 MiB for four.
4. The memory of the monitors, the worker, the storage server and raise-net stays the same within 10 % after the first 10 minutes.
5. The store under /var/lib/virtax grows, because the disks write about 40 MiB a minute at most and virtax cleans its logs later. I do not know whether it stops growing. If it does not, I say how much an hour.
6. The journal grows by the worker's two lines a minute and raise-watch's. Less than 10 MiB an hour.
7. `raise status` says yes the whole time. It may say no for less than a minute when something of the server changes (a package, a driver).

**What would be a bad outcome.** Any "WRONG", "WENT BACK" or "ENDED" row, a machine that starts anew, a number that grows without an end, or a status that says no for longer than a minute without a reason that a person can act on.

**What it cannot show.** Six hours are not weeks. One server, one kind of guest program, little traffic.
written down before the start: 2026-12-24T09:34:53Z
the callers ask since 2026-12-24T09:35:38Z
