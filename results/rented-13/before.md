# Plan for a third rented server: the installation from the public pages alone, its price, 50 rounds of two crashes, and the same crash without the keeping, written down before any of it

This page is a plan. It says nothing about what comes out. It is public before anything on the new server is changed. `what.txt` beside it has the SHA-256 of the build and of each program, and `programs/` has the programs.

**What is asked,** in this order:

1. **Can somebody who has only the public pages and the public release install it on a real server?** How long does it take, and where do the pages leave one alone?
2. **What does the build cost** that I hand in? The price on my front page was measured with builds before it.
3. **Does a third server keep its machines** through two crashes in a row, round after round, as the second one did?
4. **What does the same crash do to a machine that my build does not keep,** beside one that it keeps?

Two rented servers have crashed for me until now, both of one kind. This is another one, rented for this plan. The parts do not wait for each other's result, with two exceptions: part 3 needs an installed build, and part 4 needs a series that was held to its end.

## The server

I write this before the server exists, so I do not name its kind here. **Before anything on it is changed, [`server.txt`](server.txt) gets one dated block and is public:** `lscpu`, the memory, the drives, the network card with its driver, the firmware's way of starting, Secure Boot, the kernel and its boot line as they were delivered. Addresses, serial numbers and the provider's own ids are left out.

If it is of the same kind as one of the two servers before, that block says so at its top, and the page of the results does too. Then it is a third server and not a third kind.

## The build

The public release `build-969a6ec05115`: https://github.com/StephenSook/as-you-were/releases/tag/build-969a6ec05115. SHA-256 of its `release.txt` 6753a167ad973368ebf44bce71a041a737b3e9f2afb799915011596063cecbe8. It is the build of [`rented-11`](../rented-11/README.md) and [`rented-12`](../rented-12/README.md). Nothing in it is changed for this plan, whatever comes out.

## Part 1: the installation, from the public pages alone

**The rule:** until `raise status` says yes, only these are used: the README and [`docs/INSTALL.md`](../../docs/INSTALL.md) as they are public in commit [`76bc4fc100d9`](https://github.com/StephenSook/as-you-were/tree/76bc4fc100d97e112ce10799c08f3462064fba3c), the files of the release page, virtax's own public pages, and Ubuntu's own. No file and no script of mine that is not public, and no knowledge that is not written there.

1. The archive of the programs and `release.txt` are fetched on the server from the release page, and the archive's SHA-256 is held against `release.txt`.
2. virtax is installed from this release, and then my part with the sizes that the table in `docs/INSTALL.md` gives for this server's memory.
3. The server is restarted when the installer says so, and `raise status` is asked.
4. One machine is made and answers over its port. Nothing is crashed.

**Every command is recorded,** also the wrong ones: its begin, its end, its exit code, and the line of the page that told me to give it. `install/steps.tsv` has them, and `install/` has the terminal as it was, with a word in brackets in the place of each address, key, password and id. A program of mine puts the brackets there. It is not published, because its list names what it takes out.

**A command that no page told me is marked GAP,** with what was missing. The page of the results has the number of the gaps at its top, beside two times: from the login to the yes of `raise status`, and how much of that was waiting for restarts and downloads.

- **AS WRITTEN:** the yes came, and there was no gap.
- **WITH GAPS:** the yes came, and the page names each gap.
- **NOT INSTALLED:** no yes within 3 hours, or a file of mine that is not public was needed. Then I may put it right by hand to go on with parts 2 and 3. That is told, and it does not change this word.

Pages that turn out wrong are corrected afterwards. The page of the results says what they said before.

## Part 2: the price

It is the measurement of [`rented-cost-1`](../rented-cost-1/before.md) once more: the same three programs, the same counts, the same rule for the number and its word. Nothing crashes in it.

| Name | virtax on the server | When |
|---|---|---|
| `c-ours-1` | this release | after part 1, when its machine was taken away |
| `c-makers` | 0.1.19 as its makers publish it, after mine was taken off as `docs/INSTALL.md` says | then |
| `c-ours-2` | this release again, installed the same way as in part 1 | then |

- **All three begin alike:** after a usual restart, and when `programs/alike.sh` has ended with 0. It wants that no RAID puts its drives in order, that what Ubuntu does by itself is paused, that no machine is there, and that this Linux began the usual way. What it said is published.
- **0.1.19 and not a newer one,** because this build stands on it. Beside a newer virtax the number would mix my changes with theirs.
- **The machines:** six at a time, 2 processors and 512 MiB each, made alike. The server that asks is the one of `rented-9` to `rented-12`. It asks each of them over one connection.
- **The work:** forty turns, seven things for each machine in each turn, 1,680 rows in each measurement. One measurement took five minutes and a quarter there. <!-- not a result: read from the times in the rows of rented-cost-1 -->
- **The number** is the time of mine, both starts with the same weight, divided by that of the makers'. Above 1 mine is slower. `number.py` makes it, with the bounds that 99 of 100 draws stay in and with the control, mine before divided by mine after.
- **The words** are its words. "Slower" or "faster" only when the bounds leave out 1 and the control, and the number is 3 of 100 or more away from 1. Everything else is "not seen", with its bounds.

**What I expect,** with the numbers of `rented-cost-1` beside it. That was another server, another build of mine and a smaller kept memory.

| What is timed | There, mine / the makers' | What I expect here |
|---|---|---|
| one write of 4096 bytes, synced | 1.809 | slower, between 1.4 and 2.2 |
| one time out of the machine and in again (`cpuid`) | 1.056 | slower, between 1.03 and 1.25 |
| one question and its answer | 1.011 | not seen |
| one start of a small program | 1.008 | not seen |
| the same start again, later in the turn | 1.013 | not seen |
| counting on one processor, one count | 1.002 | not seen |

**The two pages stand side by side, and no word is made from the difference between them,** because the server, the build and the sizes are all other ones. If a number here is larger than there, the front page names the larger one.

### A database beside it

Each of the three is followed by `pgbench`, the measuring program that comes with Postgres, on the same start of the server. One machine is made for it, with 2 processors and 1 GiB. It has the official image `postgres:16-alpine` by its sum (`what.txt`), with the checksums of its pages switched on and every other setting as the image has it. With my build it is a kept machine. `pgbench` runs inside the machine, so no network is in the numbers.

`programs/bench.py` gives these commands, and no others that change anything:

```
pgbench -U postgres -i -q -s 20 postgres
psql -XqU postgres -c CHECKPOINT
pgbench -U postgres -n -M simple -c 1 -j 1 -T 60 -l --log-prefix=/tmp/bench-1-1. postgres
pgbench -U postgres -n -M simple -c 8 -j 2 -T 60 -l --log-prefix=/tmp/bench-8-1. postgres
```

- **One client, then 8 clients, three times in turn, 60 seconds each,** and a `CHECKPOINT` before each. That is six runs for each of the three, and 18 in all.
- **The table has every run:** its transactions a second. Beside them stand the median and the worst one, the average time and the time in which 99 of 100 transactions were done, each with its median and its worst, and the longest transaction of all.
- **The number** is the median of the makers' three runs divided by the median of my six. The control is my median before divided by my median after, so it is one pair of starts and no more. **More or fewer is said only** when three things are so: each of the makers' three runs lies on the same side of all my six, the number is farther from 1 than the control, and it is 3 of 100 or more away from 1. Else it is "not seen".
- **The two do not promise the same.** With mine a synced write is on the server's own drives before it is answered. With virtax alone a flush is answered as soon as the storage server has the write. virtax's page on [writes and flushes](https://docs.virtax.dev/internals/storage#writes-and-flushes) says of it: "It waits neither for the worker's own disk nor for the pool." The page of the results says this beside the number.
- No run is left out and none is made again. A run with a failed transaction ends the measurement, and then there is no number.

**What I expect:** fewer transactions than with the makers' virtax, because each one ends with a synced write. With one client the makers' does between 1.2 and 2 times mine. With 8 clients several transactions share one write, so the difference is smaller, between 1.05 and 1.8 times.

### When something is missing, or the time is short

A measurement that breaks off stays in the table with its reason and is not made again. Without all three there is no number, and the page says so.

**Part 2 is over by 31 December, 11:00 UTC,** so that the series has its time. When that cannot be kept, `pgbench` is left out first, and then the rest of part 2. What was left out is told. The number of the rounds in part 3 is never made smaller for it.

## Part 3: 50 rounds of two crashes

**It is a counted series.** The rules are those of [`rented-11`](../rented-11/before.md), and only what stands here is different.

**Before round 1** the trial of `rented-9` is made on this server, without a crash. No round begins before it has gone through, and the page tells each try. No crash is ordered on this server before round 1.

### One round

One usual start of the server. Both machines of [`rented-9`](../rented-9/before.md) are made and get their load: the asked one with its two connections, and the loaded one, which writes 25 MiB a second and has every number confirmed. Then a crash on a drawn processor, and after the comeback one on processor 0, without a restart in between. Each is ordered by `echo c > /proc/sysrq-trigger`, 5 seconds after both machines are found to work.

- **The processor of each round's first crash is drawn,** out of all but processor 0. The 50 numbers come from one round of the public beacon drand. A dated line in `starts.txt` names that round before it is due, and after `server.txt` is public, because the draw needs the number of processors.
- **Why processor 0 comes second:** Linux gives that number to the processor on which it starts, so it is the one that had crashed before. In that setup the row of `rented-9` was lost.
- **After each comeback** the same is read as in `rented-11`: the interrupts twice, the kernel's lines on the timer, the interrupt controllers and the drives, `checks-116.sh`, 8 GiB of memory for 60 seconds, each device, the kernel's log and the console.

### What is filled in after the server exists

The programs of `rented-11` were written for the second server. What belonged to that one is no longer in them. It is in one file, [`programs/server.json`](programs/server.json), and it has empty places when this plan is public:

- how many processors there are to draw from, and how many of them are the first thread of a core
- the network card's driver, and the places of its ports
- the places of the graphics unit and of its USB controller, which the look after a second crash asks for

`programs/look.py` reads these on the new server and fills the file in. I read it, and then it is public together with `server.txt`, before the beacon's round is named. So is the SHA-256 of the list of orders that `gate.py` lets through. That list has one order for each processor, so it cannot be made earlier. The list itself is not published, as in `rented-9`. With one empty place in it `round.py` plays nothing. **No program is changed after this plan is public,** in no part. If one has to be, that part does not begin before the change is public with its reason, and the page tells it at its top. **Some are not changed at all, for no reason:** the three counters and the repaired one, `word.sh`, the judge in `beside.py`, the words, and the rules that end the series.

When the card has another driver than `ice`, the look at its two ports is left out, and the page says so.

**What the programs were tried with:** [`tests.txt`](tests.txt) has 81 cases without a server, 0 of them wrong. After that they were practised on virtual servers inside the server that asks, on 29 December. [`practice.txt`](practice.txt) has each time with what came of it. None of it is counted, and none of it says anything about a real server.

`round.py` is `trial.py` of `rented-11` with five differences, which stand at its top. Two of them close gaps that an outside reading had found in `rented-12`: the time is asked once more right before the order that crashes the server, and a first yes of `raise status` later than 240 seconds is not held.

### The third counter, and a repaired one beside it

**The third counter decides as it did in `rented-11` and `rented-12`, unchanged.** In 2 of 25 rounds of [`rented-12`](../rented-12/README.md#what-was-not-held), both of them hangs, it said NOT KNOWN although no line was wrong and no clock was off: many lines had been held back on their way and came together. If that happens here, the round is not held, and the series ends.

**A repaired one is printed beside it, for every round, and decides nothing.** [`third.diff.txt`](third.diff.txt) has the change, 15 new lines for 1 old one. It allows for every late line, and it looks at the machine's clock itself: whether it is more than a second ahead at any time, or behind at the end. The table of the page has both readings, and where they differ the page says why.

**Why it does not decide:** it is better at one thing and worse at another.

- **83 published recordings** of this kind were read by both ([`both-readings.txt`](both-readings.txt)). 80 have the same last line, and every LOST stayed LOST. Two of the others are those two hangs, which read HELD with the repaired one.
- **The third one goes the other way.** It is the round of 100 crashes on a virtual server ([`hundred`](../hundred/README.md)). It was "HELD through 100", and the repaired one says NOT KNOWN, because that machine's clock was 11 seconds behind after 100 crashes, about a tenth of a second for each. The page of that round says of the third counter's clocks: "Nothing on this page rests on that."
- **20 cases** have the machine's clock changed on purpose in copies ([`third-tests.txt`](third-tests.txt)). The repaired one finds a jump of 20 seconds that the second reading of `rented-12` had missed, and a clock that loses 2 seconds little by little, which the unchanged one calls held.
- **In three of those cases only the unchanged one is right.** The machine's clock falls 3, 5 or 10 seconds behind and then jumps back to the time. To the repaired one that looks like lines that were held back, and it says HELD.

### How many rounds, and why 50

A round of `rented-11` took 6.3 minutes, on the second server. <!-- not a result: 10 rounds from 04:28:10 to 05:31:06 UTC --> Here it can take longer. No round begins after 31 December, 17:45 UTC, so many can begin:

| The series begins | Rounds, 6.3 minutes each | Rounds, when each takes a fifth longer |
|---|---|---|
| 30 December, 18:00 UTC | 227 | 189 |
| 31 December, 00:00 UTC | 170 | 142 |
| 31 December, 06:00 UTC | 113 | 94 |
| 31 December, 09:00 UTC | 84 | 70 |
| 31 December, 11:00 UTC | 65 | 54 |
| 31 December, 12:30 UTC | 51 | 42 |

**The number is 50, fixed here,** and not as many as fit: a series that may go on until it looks good shows less. 50 rounds are 100 crashes and take between 5 and 6 and a half hours. <!-- calculated: 50 rounds of 6.293 minutes are 5.24 hours, and 6.29 hours with a fifth more -->

- **Begun by 10:45 UTC,** the 50 and part 4 fit, also when each round takes a fifth longer. Part 4 is counted with four rounds of 8 minutes. <!-- not a result: an estimate -->
- **Begun by 11:30 UTC,** the 50 still fit when each takes a fifth longer. Then there is no time for all of part 4.
- **Begun by 12:30 UTC,** the 50 fit only when no round takes longer than on the second server, and part 4 falls out.
- **After 12:30 UTC the series does not begin at all.** Then the title says that no round was played. A smaller number is not chosen on that day.

### When it ends

- **After 50 held rounds.**
- **At the first round that is not held.** No crash is ordered by this plan after it, and no round is added. That is so for every reason, also when the fault lies in my programs, in a counter, or in the line between the two servers.
- **At 31 December, 17:45 UTC, no round begins any more,** and no crash is ordered after 18:00 UTC. The programs ask the time before each round and once more right before each order. Then the title says how many were played of the 50, and the series is not called held.
- **When the server does not come back from a usual restart between two rounds** within 15 minutes, it is reset once over the provider's panel, and what its console showed is kept. The round before keeps its word, and the page tells the restart at its top. The second time the series ends there.

## The words

| Word | When | What follows |
|---|---|---|
| **HELD** | All three counters say so: the loop, `tests/hundred/count.py` and the third counter, `tests/hundred-count/count.py` of the branch `wip/hundred-third-count`. Both crashes are whole by the list of `rented-9`, and `checks-116.sh` ended with 0 after each. As in `rented-11`, no order of a drive stood still, and with the driver `ice` the kernel's log shows that one port of the card was through its start before the other one began. | The next round |
| **NOT BEGUN** | The round broke off before its first crash was ordered. | It is started again, at most twice, and each start is told. After the third time the series ends. |
| **NOT HELD** | A crash was ordered, and something of "held" is missing. So also when a counter says NOT COUNTED or NOT KNOWN, when the counters do not agree, when my program broke off, when it is not known whether the order arrived, or when I logged in to the server by hand while the round ran. | The series ends |
| **LOST** | A round that is not held, and in which a machine did not go on: it or its program started anew or gave no answer any more, one of the three connections ended, or a confirmed number is missing or wrong. | The series ends |

- `pair.sh` writes the word of each round, by the rules in `word.sh`, with what each counter said. The third counter is in it. When it wrote NOT HELD and the files show one of the four things in the row of LOST, the page says LOST.
- **`raise status` has to say yes within 240 seconds after the panic.** A later yes is not held, and `round.py` looks at it. The page gives the time of the first yes for each crash.
- **A long silence alone ends nothing until 180 seconds.** The longest one of each connection stands at the top of the page, over every round.
- When all three counters say HELD and the page of the results finds something wrong in the files, the round is not held.

## What I expect of part 3

50 of 50. I am less sure of it than the number sounds, for three reasons:

- **An interrupt that stays stuck** came at 1 of 8 crashes of the kind in which it can come, with the repair in place ([the count](../rented-11/README.md#the-crash-with-the-stuck-interrupt)). That kind needs a round whose first crash was on the first thread of a core. If this server has 16 processors on 8 cores, about 23 of the 50 rounds are such, and about 3 stuck interrupts are to be expected. With none in 50 rounds, the series would say nothing on the repair. Each one is told, with what the build ended.
- **The third counter can say NOT KNOWN of a round in which nothing was wrong.** It did so in 2 of 5 hangs of `rented-12`, and in none of the ten rounds of `rented-11`, which are the kind played here.
- **The driver of the network card** had failed in 2 of 82 starts with both ports at once. This build starts them one after the other, and it has not failed so. If this server has another card, that says nothing here.

## Part 4: the same crash, with and without the keeping

**My build can run a machine that is not kept beside one that is.** The worker that starts it is without the setting `VIRTAX_KEEP_MACHINES`, as in [`rented-cost-2`](../rented-cost-2/README.md), and `raise status` says "yes, except 1 machine" then. After a crash the worker starts such a machine anew from its disks, so says [`docs/RAISED.md`](../../docs/RAISED.md). **I have not crashed a real server with both on it yet,** only virtual ones, in practice.

**It is not in the 50.** Other machines, and one of a kind that no counted crash was played with, make it another setup. It must not end the series, and the series must not count it.

**Three rounds of one crash, after the 50.** One crash and not two, because the worker that starts the other machine anew has the setting again, so from then on both are kept. Before them one round is played without a crash.

One round, after a usual start of the server:

1. `programs/database.sh` makes two machines of the same Postgres as in part 2, first the one that is not kept. Each has to answer, and then everything is written to its disk (`sync`). In practice a crash soon after the first start took a line of the image's own settings that had not reached the disk, and the machine that is not kept then refused every caller. The round does not begin unless the first line of `raise status` ends with "yes, except 1 machine".
2. `programs/beside.py` opens two connections to each, from the server that asks, with `psql` 16.16. That lies there in a folder, out of Ubuntu's own package, and is not installed. One opens a transaction, writes a row and leaves it open. The other one writes a number, waits until it is confirmed, and writes the next.
3. After 10 seconds the crash is ordered, on the processor that round 1, 2 or 3 of the series had for its first one. **The open transactions are committed only when both writers have been silent for a second,** so that no commit can arrive before the crash. `beside.py` wants that silence in both files, or the round is not as said.
4. At the end each machine is asked for all its numbers, and Postgres's own checks look at both databases (`programs/database-checks.sh`): `pg_amcheck` at every table and every index, and `pg_basebackup` at the checksum of every page on the disk. `pg_checksums` is not used, because it wants a Postgres that was stopped, and that would end the machine.

| Word of a machine | When |
|---|---|
| **WENT ON** | No connection ended. The transaction that was open was committed, by the same process of Postgres, on the same connection, and its row is there. Every confirmed number is there. |
| **STARTED ANEW** | Both connections ended, Postgres has a later start, and the row of the open transaction is not there. |
| **OTHER**, **NOT KNOWN** | Everything else |

- **BOTH AS SAID** is a round in which the kept one went on, the other one started anew, no confirmed number is missing in either, and Postgres's own checks find nothing in either. `beside.py` reads their last line itself.
- Everything else is **NOT AS SAID**. The first such round ends part 4, and it stands at the top of the page. So also when the machine that is not kept goes on: then something is not as I understand it.
- **NOT BEGUN** is a round without an order, as in part 3. It is started again, at most twice, and each start is told. After the third time part 4 ends.
- **When the series ended before its 50 rounds, this part is not played,** because this plan orders no crash after that. Its rounds have the same last moments: none begins after 17:45 UTC, and `beside.py` asks the time again right before the order.

**What I expect:** three of three as said. The other machine needed 27 seconds until it answered again on a virtual server in practice, and I do not know how long it needs here. The page gives that time for each round, beside the silence of the kept one.

## What is published, whatever happens

All of this, also when the installation fails, a measurement breaks off or a round is lost:

- `server.txt`, and `install/` with every command, its time and every gap
- the three measurements with every row and every run of `pgbench`, or what there is of them, and what `number.py` and `bench.py` say
- every round with its raw files, also those that did not begin, and the console of each loss whole
- `starts.txt` with each start, written before it, and its end
- the rounds of part 4, each with its files and with what Postgres's own checks said
- every other crash of this server that was ordered, if there is one, with its reason
- **what was not ordered, in any part:** each crash, each hang and each restart that failed, with the console of it
- each login by hand while a round ran, if there was one, with its time and its reason. That round is not held
- what differs between this plan and what was done

**If the server is exchanged for another one, or its system is installed anew,** the page says so at its top with the reason, and `server.txt` gets a second block. What was measured or played before stays on the page.

The page comes before 2 January 2027, 12:00 UTC, with what there is by then. Its title has the number of the held rounds, and a loss stands in its first sentence. Addresses, keys and the provider's ids are taken out of the files, and a word in brackets stands in their place.

## What it cannot show

- **That these machines always go on.** With 50 of 50 held the true share of rounds could still be 93 of 100. <!-- calculated: Clopper-Pearson, two-sided, 95%, 0.025^(1/50) = 0.929 -->
- **That others install it without a gap.** It is done once, and by me. I wrote the pages, so I may pass over a gap without seeing it.
- **The price on other servers, or with many machines that write at once.** The makers' build is measured in one start of the server only, and `pgbench` plays in one machine at a time.
- **That a machine that is not kept always comes back with its database.** That is Postgres's own work after a crash, seen three times at most.
- **A crash that is not ordered.** Other ways to die are in [`rented-12`](../rented-12/README.md), on the second server.
- One server, one kernel, two machines at a time.

## The orders and the logins, and until when they are allowed

- **The server that asks** is the one of `rented-9` to `rented-12`. It asks the machines, records the console and orders the crashes. Nothing is installed on it, it is not restarted, and no crash is ordered on it.
- **It gets a key of its own for the new server.** `gate.py` on the new server refuses every order that is not on its list. The list's SHA-256 is added to `what.txt` when it is made.
- **A key on my own computer signs the logins on the new server's console,** one at a time. Neither key is ever on another server.
- **Both are allowed for this plan and for the live page after it, and for nothing else. They end on 4 January 2027, 06:00 UTC.** Then the key is taken off, the signing ends, and the page says when that was done and how it was looked at.
- While a round runs I do not log in to the new server by hand. If I do, that round is not held. Between two rounds a script restarts it, checks it and takes the machines of the round before away.

**The live page has a plan of its own,** and no crash of it counts here. If this plan ends in a loss, the live page begins only if I say yes again after I have seen that loss; if it begins, it says that loss at its top. It stops after two losses in a row, or after three in all.
