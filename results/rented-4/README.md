# 100 crashes of the rented server under load

100 real panics of the server's Linux, under four loads and at drawn moments. **In 100 of 100 the machine went on**, with the same memory, the same connections and every confirmed write on its disk. <!-- fact: rented-4-went-on-after-100 -->

| Load | Machines at once, with the one of `deaf.py` | The judged machine went on |
|---|---|---|
| `idle`: nothing beside it | 2 | 25 of 25 <!-- fact: rented-4-idle-after-100 --> |
| `net`: one connection between two more machines, as fast as it can | 4 | 25 of 25 <!-- fact: rented-4-net-after-100 --> |
| `disk`: one more machine writes up to 100 MiB a second, and beside that single writes that it confirms | 3 | 25 of 25 <!-- fact: rented-4-disk-after-100 --> |
| `eight`: six more machines that count traps | 8 | 25 of 25 <!-- fact: rented-4-eight-after-100 --> |

<!-- not a result: the second column is how each load was made, and the 100 MiB are its limit -->

- All 100 of 100 rounds are whole. That is more than "went on": the load, the second machine, the old connection and the clocks were right too. <!-- fact: rented-4-whole-after-100 -->
- All 75,860 writes that the judged machine had confirmed when the panic showed on the server's console were on the disk afterwards. <!-- fact: rented-4-confirmed-before-on-disk-metal-de53afe1-de53afe1 --> The plan [fixes that moment](before.md): it is when the panic's line arrives on `server-b`. Over the whole rounds it confirmed 118,682, and those were all on the disk too. That is the sum of the column `confirmed` in `again.txt`. <!-- not a result: the sum of the 100 rows, counted again by tests/rounds/test_readme.py -->
- The caller heard nothing for 1,842 to 3,535 ms, in half of the rounds for 2,121.5 ms or less. <!-- fact: rented-4-silent-after-100, rented-4-silent-half-after-100 -->

## What 100 of 100 can show

If the 100 rounds are independent and each has the same chance, the true share for crashes like these is at least 96.3%, with 95% confidence (Clopper-Pearson, two-sided). <!-- fact: rented-4-went-on-after-100, rented-4-least-after-100 --> The rounds cannot show that they are: it was one server, crashed again and again, under four loads. The bound is about this server, this build, these loads, and crashes that are ordered like these. It says nothing about other servers. The other place that the plan had fixed was round 50. There it was 50 of 50, and at least 92.8%. <!-- fact: rented-4-went-on-after-50, rented-4-least-after-50 -->

`python3 results/rented-4/count.py` counts the rounds from the files of this folder. It was public before the first crash, and so was the rule in [`before.md`](before.md).

## What was done

Played from 26 December 2026, 21:24 UTC, to 27 December, 11:21 UTC, as `before.md` says. The plan, the order and the seeds were public before the first crash. The plan is commit 3d8ac48ab on the branch `wip/many`, and `before.md` here is that file byte for byte. GitHub has its push at 21:06:49 UTC on 26 December 2026 (`gh api "repos/StephenSook/as-you-were/activity?ref=refs/heads/wip/many"`). The first of the 100 crashes was ordered at 21:27:38 (`orders.jsonl`). <!-- not a result: two times of that evening --> All rounds that were ordered are here, and none was replaced.

The build is de53afe1b, the release. In each round a machine made with `vx` counted, wrote each number to its disk and answered a caller on another server over connections that stayed open. It alone is judged. A second machine was asked over new connections by `deaf.py`. Beside them ran one of the four loads. Then the running kernel was made to panic (sysrq c), and the server's second Linux took over. After each round the server was restarted into its first Linux.

**Practice.** One round with each load came before the 100. All four are whole. They are in `practice/` and do not count. <!-- not a result: uncounted practice, trials.txt -->

**Ordered after `raise status` had said yes.** The script asked it right before each order, and it said yes in 100 of 100 rounds. <!-- fact: rented-4-raise-said-yes --> The panic came 14.8 to 45.5 s after the question, because the judges play their three cases in a drawn order and the crash is held for a drawn time. <!-- fact: rented-4-raise-to-panic --> One start was not begun, because `raise status` said no. That was a false alarm of mine. Nothing was crashed by it, and [`trials.txt`](trials.txt) has its time and its reason.

## Why ten rounds were silent for longer

In 10 rounds the caller heard nothing for more than 3 s. <!-- fact: rented-4-over-three --> The machine was not away for longer in them. By the packets it was sending again after 1.84 to 2.43 s in all 100 rounds, in half of them after 2.11 s or less. <!-- fact: rented-4-again, rented-4-again-half -->

What took longer was the caller's own TCP. It repeats an unanswered question after pauses that double: after about 0.2, 0.4, 0.8 and 1.5 to 1.8 s, and then only after 3.1 to 3.5 s. <!-- not a result: the repeats of each round, in longer.txt --> All repeats up to 1.8 s were too early, because the machine was not back yet. <!-- not a result: the shortest and the longest in longer.txt --> So a client that is to live through such a crash has to wait for longer than that.

**A try that comes too early is not enough to explain these ten.** Until 28 December this page gave it as the reason, and 51 of the 90 other rounds have such a try too. <!-- not a result: read out of the packets by repeats.py, in repeats.txt --> What differs is whether the machine already had the question when its last packet before the silence left:

| At that moment | Rounds | The caller heard nothing for |
|---|---|---|
| No question was open: the machine had confirmed all that the caller had sent | 39 | 1,900 to 2,435 ms |
| A question was open, and its first sending had reached the machine. The machine answered it as soon as it was back, and needed no repeat | 51 | 1,842 to 2,326 ms |
| A question was open, and its first sending had not reached the machine. It got it with the sixth sending, 3.13 to 3.51 s after its last packet | 10 | 3,349 to 3,535 ms |

<!-- not a result: read out of the packets by repeats.py, in repeats.txt, and held to this table by tests/rounds/test_repeats.py -->

Each sending has a time stamp of its own, and the machine's confirmation names the one that it is for. That is how the packets tell the first sending from a repeat. **Not known:** where the first sending was lost in these ten. The packets were recorded at the caller, and they do not show whether the server's network card, its Linux or the machine did not take it in.

These numbers are not from `count.py`, and they were not in the plan. `longer.py`, which reads them from the packets, was written after the rounds had begun, and `repeats.py` after they had ended.

## The old connections

In ten rounds, one of each ten, one more machine was asked over a connection that was opened before the crash and never again. In 10 of 10 it was still answered 600 s after the comeback. <!-- fact: rented-4-old-went-on --> Each of these connections had one long silence, of 3.4 to 3.5 s. <!-- not a result: old.txt of the ten rounds, an uncounted machine -->

## A third count, and seven rounds that it does not decide

`tests/second-count`, which is published with the release, was written apart from both judges and before these rounds. From the raw files alone it says `WENT ON` for 93 of the 100 and `NOT KNOWN` for 7. For none does it say that the machine began anew. <!-- not a result: second-count.txt, a count beside the judges -->

In these seven all its checks but one are right. That one compares the clocks of the machine and the caller around the crash. In five rounds an answer that the machine had written before the crash reached the caller only after it. In the other two the last answer before the silence came about 0.2 s late. So the two readings that it takes do not belong together there. Over the whole of each of the 100 rounds the two clocks went apart by 4 ms or less, and my own comparison (`clocks.txt`) says of all 100 that they fit. <!-- not a result: read out of second-count.txt and the program's long form -->

## What each round shows beside the crash

Without a crash the judges say PASS, and after a planned restart of the machine they say FAIL, as they must. So each round shows too that the judges can say no.

The computer that gives the orders fetched the files. It recorded nothing that a judge needs: `server-b` recorded the console of `server-a` from outside.

## What it does not show

One server, one kind of processor (AMD EPYC 4245P), one kernel, small machines, a panic that was ordered. No hang, no lost power, no broken drive. The caller was in the same data centre. The server had been restarted before each round, so nothing here was old.

## Four more crashes, for the film

After the 100 the same server was crashed four more times while a screen was recorded. No number of this page counts them. [`takes.md`](takes.md) is their plan, and [`takes.txt`](takes.txt) says what came out.

## The files

- `order.txt` has every round with its seed, load and waits, `what.txt` the release and the judges, `trials.txt` the practice and the start that was not begun.
- `counted.txt` is what `count.py` and `counted.py` print, `longer.txt` what `longer.py` prints. `longer.py` needs the unpacked folder: `python3 results/rented-4/raw.py unpack results/rented-4 <new folder>`.
- `repeats.txt` is what `python3 results/rented-4/repeats.py` prints. It reads the packed files as they are.
- `second-count.txt` is what the third count prints.
- `again.txt` is what both judges say today, from the files alone. To ask them yourself, with Linux and Go: `python3 results/rented-4/raw.py again`.
- `open/h-001/guest.jsonl` has the answers of the first round as they are in its archive. The website plays this round, and its links lead to the lines of that file. It was not chosen for what it shows: it is the one with the lowest number.
- In each round `raw.tar.xz` holds the large files, and `raw.txt` lists all of them with length and SHA-256. Beside it lie the word of the round, what the load and the second machine said, the console, and the server before and after.
