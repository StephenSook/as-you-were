# What the build that is handed in costs: a synced write takes 1.52 times as long

This is what came of [the plan](before.md) that was public before the first of its measurements. The build is the public release `build-969a6ec05115`, beside virtax 0.1.19 as its makers publish it, on the third rented server. That server had crashed 103 times for [`rented-13`](../rented-13/README.md) by then.

**A synced write takes 1.521 times as long as with the makers' virtax, and one time out of the machine and in again 1.060 times.** In the other four things no difference is seen: a question and its answer, the start of a small program, the same start again, and counting. With `pgbench` and 8 clients the makers' virtax does 1.702 times the transactions of mine. With one client nothing is seen.

All six words are the ones that the plan had expected. All three measurements are whole.

## The times

Each number is the time of mine divided by that of the makers'. Above 1 mine is slower. The bounds are what 99 of 100 draws stay in. The control is mine before divided by mine after.

| What is timed | Mine / the makers' | The control | The word | What I had expected | In `rented-cost-1` |
|---|---|---|---|---|---|
| one write of 4096 bytes, synced | **1.521** (1.492 to 1.553) | 0.998 (0.976 to 1.022) | **slower** | slower, between 1.4 and 2.2 | 1.809 |
| one time out of the machine and in again (`cpuid`) | **1.060** (1.057 to 1.064) | 1.000 (0.994 to 1.005) | **slower** | slower, between 1.03 and 1.25 | 1.056 |
| one question and its answer | **1.017** (1.000 to 1.030) | 1.005 (0.985 to 1.024) | **not seen** | not seen | 1.011 |
| one start of a small program | **1.004** (0.995 to 1.013) | 1.002 (0.991 to 1.012) | **not seen** | not seen | 1.008 |
| the same start again, later in the turn | **1.009** (1.004 to 1.013) | 1.001 (0.996 to 1.007) | **not seen** | not seen | 1.013 |
| counting on one processor, one count | **0.997** (0.982 to 1.010) | 0.995 (0.980 to 1.004) | **not seen** | not seen | 1.002 |

- **Why a write is dearer:** with mine it is on the server's own drive before it is answered, and with virtax alone it is not (below).
- **The words are those of the plan.** "Slower" or "faster" only when the bounds leave out 1 and the control, and the number is 3 of 100 or more away from 1.
- **The last column is another server, another build of mine and a smaller kept memory.** No word is made from the difference between the two columns.
- **The two servers stand in different cities here,** and one question and its answer takes about 17 thousandths of a second on that way. So that row cannot show some millionths more or less, whatever comes out.
- 1,680 rows in each of the three, 40 turns of six machines. None is left out. [`number.txt`](number.txt) is what `number.py` said.

## `pgbench`

**With 8 clients the makers' virtax does 1.702 times the transactions of mine.** Each of its three runs is above all six of mine. With one client it is 1.104 times, and that is **not seen**, because the runs overlap: its worst one is slower than my best one.

| Clients | virtax on the server | Transactions a second, each run | Median | 99 of 100 within, median and worst | The longest one |
|---|---|---|---|---|---|
| 1 | mine, before | 2308, 2325, 2190 | 2308 | 0.89 and 1.11 ms | 89 ms |
| 1 | the makers' | 2412, 2558, 2597 | 2558 | 0.56 and 0.58 ms | 64 ms |
| 1 | mine, after | 2376, 2508, 2228 | 2376 | 0.80 and 1.07 ms | 89 ms |
| 8 | mine, before | 4158, 3968, 3921 | 3968 | 4.43 and 4.51 ms | 70 ms |
| 8 | the makers' | 7210, 6734, 6591 | 6734 | 2.44 and 2.52 ms | 49 ms |
| 8 | mine, after | 4213, 3945, 3934 | 3945 | 4.43 and 4.46 ms | 73 ms |

- **The control,** mine before divided by mine after, is 0.971 with one client and 1.006 with 8.
- **I had expected something else for one client:** between 1.2 and 2 times. With 8 clients 1.702 lies between the 1.05 and 1.8 that I had written down.
- **The two do not promise the same.** With mine a synced write is on the server's own drive before it is answered. With virtax alone a flush is answered as soon as the storage server has the write. virtax's page on [writes and flushes](https://docs.virtax.dev/internals/storage#writes-and-flushes) says of it: "It waits neither for the worker's own disk nor for the pool."
- **`rented-13` had its own runs,** and they stay there: 1.079 with one client, not seen, and 1.720 with 8, more.

## What differs between the plan and what was done

- **The key of the server that asks had another command during the measurements.** [`changes.txt`](changes.txt) has the reason and the times. It was public before it was done.
- **One try with one turn went before the first measurement,** as the plan says. Its 42 rows are in `try-1/`, and they are not counted.
- Nothing else. Each monitor was found on the first asking in all three, so the one mended step had nothing to do.

## Files

| Where | What |
|---|---|
| [`before.md`](before.md), [`what.txt`](what.txt), [`changes.txt`](changes.txt) | the plan, the sums, and what was done around it |
| `c-ours-1/`, `c-makers/`, `c-ours-2/` | for each measurement: its rows (packed with `xz`), what the programs and `alike.sh` said, and the logins of the server while it ran |
| [`facts.py`](facts.py), [`facts.txt`](facts.txt) | the numbers of this page that other pages name, made from the rows again. Written after the measurements |
| [`pgbench/`](pgbench/) | every run of `pgbench`, and [the table](pgbench/table.txt) |
| `programs/` | the one program that is new, and its test |
