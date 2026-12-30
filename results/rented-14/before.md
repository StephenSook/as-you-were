# Plan for the price once more: what the build that is handed in costs, on the third rented server, written down before it is measured

This page is a plan. It says nothing about what comes out. It is public before its first measurement. `what.txt` beside it has the SHA-256 of the build and of each program, and `programs/` has the one program that is new.

**Why once more:** part 2 of [`rented-13`](../rented-13/before.md) was to give this number, and it has none. Its measurement of the makers' virtax broke off before its first turn, on 30 December. That plan says: "A measurement that breaks off stays in the table with its reason and is not made again. Without all three there is no number, and the page says so." So nothing was made again there, and this is a plan of its own.

**What had happened:** before the first turn, `measure.py` finds out which of the numbers of KVM belong to which machine. It asks one machine alone and looks whose exits grow. The largest growth has to be 5 times the next one, or it ends. For the first machine it was 10,814 against 2,726, which is 3.97 times. So another machine had many exits in the same moments. I do not know why. <!-- not a result: both numbers stand in the last lines of that program, which results/rented-13 has with its results -->

## What is asked

**What does the build cost that I hand in?** The price on my front page was measured with builds before it.

Nothing crashes here, and nothing here decides anything about the 50 rounds of `rented-13`.

## The server and the build

- **The server** is the one of `rented-13` ([`server.txt`](../rented-13/server.txt)). When this begins, it has crashed for that plan, as often as its page says. The one that asks is the same too.
- **The build** is the same: the public release `build-969a6ec05115`, https://github.com/StephenSook/as-you-were/releases/tag/build-969a6ec05115. Beside it stands virtax 0.1.19 as its makers publish it.

## The three measurements

| Name | virtax on the server | When |
|---|---|---|
| `c-ours-1` | this release | after `rented-13` has come to its end |
| `c-makers` | 0.1.19 as its makers publish it, after mine was taken off as `docs/INSTALL.md` says | then |
| `c-ours-2` | this release again, installed the same way | then |

**All three are measured anew.** No row of `rented-13` is taken over, and none of its rows goes into a number here. From the rows that it has I have made no number before this page is public, and I have not looked at them.

Everything else is as in part 2 of `rented-13`, and that is as in [`rented-cost-1`](../rented-cost-1/before.md):

- **All three begin alike:** after a usual restart, and when `programs/alike.sh` of `rented-13` has ended with 0. What it said is published.
- **The machines:** six at a time, 2 processors and 512 MiB each, made alike. The other server asks each of them over one connection.
- **The work:** forty turns, seven things for each machine in each turn, 1,680 rows in each measurement.
- **The number** is the time of mine, both starts with the same weight, divided by that of the makers'. Above 1 mine is slower. `number.py` makes it, with the bounds that 99 of 100 draws stay in and with the control, mine before divided by mine after.
- **The words** are its words. "Slower" or "faster" only when the bounds leave out 1 and the control, and the number is 3 of 100 or more away from 1. Everything else is "not seen", with its bounds.

**One thing is different, in `measure.py`.** Which monitor a machine has is asked up to five times, 10 seconds apart, and not once. The rule of 5 times stays, two times in a row. Each time that was not clear is written down and published. After the fifth the measurement ends as before. All of this is over before the first turn, and it changes nothing in a turn. `programs/test_measure.py` plays it with three machines that are not real: not clear once, four times and five times.

**One try is made before the first measurement,** with one turn, to see that the programs run. It is not counted, and the page names it.

## The database beside it

As in `rented-13`: each of the three is followed by `pgbench` on the same start of the server, with the same machine, the same commands and the same program, `programs/bench.py` there. One client and then 8, three times in turn, 60 seconds each.

- **The number** is the median of the makers' three runs divided by the median of my six. The control is my median before divided by my median after.
- **More or fewer is said only** when each of the makers' three runs lies on the same side of all my six, the number is farther from 1 than the control, and it is 3 of 100 or more away from 1. Else it is "not seen". "Farther" is meant as a ratio here: 1.25 and 0.8 are equally far from 1. In `rented-13` that was not said clearly.
- **The two do not promise the same.** With mine a synced write is on the server's own drives before it is answered. With virtax alone a flush is answered as soon as the storage server has the write. virtax's page on [writes and flushes](https://docs.virtax.dev/internals/storage#writes-and-flushes) says of it: "It waits neither for the worker's own disk nor for the pool." The page of the results says this beside the number.
- **`rented-13` has runs of `pgbench` too.** They stay there, with their own table and their own words. The two are not put together, and the page of the results shows both, also when they do not agree.

## What I expect

The same as in `rented-13`, because I have seen nothing since. The numbers of `rented-cost-1` stand beside it. That was another server, another build of mine and a smaller kept memory.

| What is timed | There, mine / the makers' | What I expect here |
|---|---|---|
| one write of 4096 bytes, synced | 1.809 | slower, between 1.4 and 2.2 |
| one time out of the machine and in again (`cpuid`) | 1.056 | slower, between 1.03 and 1.25 |
| one question and its answer | 1.011 | not seen |
| one start of a small program | 1.008 | not seen |
| the same start again, later in the turn | 1.013 | not seen |
| counting on one processor, one count | 1.002 | not seen |

`pgbench`: fewer transactions than with the makers' virtax. With one client the makers' does between 1.2 and 2 times mine, with 8 clients between 1.05 and 1.8 times.

## When something is missing, or the time is short

- A measurement that breaks off stays in the table with its reason and is not made again. Without all three there is no number, and the page says so. There is no third plan for it.
- **All three are over by 1 January 2027, 06:00 UTC,** or there is no number. When the time is short, `pgbench` is left out first.
- When a number here is larger than the one on the front page, the front page names the larger one.

## What is published, whatever happens

Every row of each measurement, what the programs said, what `alike.sh` said before each of the three, each run of `pgbench`, and `number.py`'s and `bench.py`'s own words. Addresses are left out. The page of the results is `README.md` beside this one.
