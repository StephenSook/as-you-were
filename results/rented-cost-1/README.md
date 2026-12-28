# What a machine costs while its server is protected against a crash

Measured on 25 December 2026 as `before.md` says, which was public before the first measurement. Nothing crashes here, no judge has a word in it, and it is no part of the eight crashes of `results/rented-2` and `results/rented-controls-2`. The rule that makes the number and its word was fixed before too (`number.py`).

**What came out.** With As You Were a machine is

- slower in: one write of 4096 bytes, synced (1.809, 1.727 to 1.881), one time out of the machine and in again (`cpuid`) (1.056, 1.053 to 1.059).
- faster in: none of the six.
- in the others the rule says "not seen": one question and its answer (1.011, 0.957 to 1.071), one start of a small program (1.008, 1.001 to 1.014), the same start again, later in the turn (1.013, 1.009 to 1.017), counting on one processor, one count (1.002, 0.988 to 1.013). That is not "no cost". The bounds say how large a difference could still be there.
- one start of a small program: the bounds leave out 1, so there may be a small difference (1.008). It is under the 3 of 100 that the rule asks for, so by the rule it is not called one.
- the same start again, later in the turn: the bounds leave out 1, so there may be a small difference (1.013). It is under the 3 of 100 that the rule asks for, so by the rule it is not called one.

The number is the time of my build divided by the time of the makers', so above 1 mine is slower.

| What was timed | Mine / the makers' | 99 of 100 of the draws are in | Control: mine before / mine after | Word |
|---|---|---|---|---|
| one question and its answer | 1.011 | 0.957 to 1.071 | 1.026 | not seen |
| one write of 4096 bytes, synced | 1.809 | 1.727 to 1.881 | 1.103 | slower |
| one start of a small program | 1.008 | 1.001 to 1.014 | 1.001 | not seen |
| the same start again, later in the turn | 1.013 | 1.009 to 1.017 | 1.002 | not seen |
| counting on one processor, one count | 1.002 | 0.988 to 1.013 | 0.999 | not seen |
| one time out of the machine and in again (`cpuid`) | 1.056 | 1.053 to 1.059 | 1.005 | slower |

<!-- not a result: `number.txt`, made by `number.py` out of the three `rows.jsonl` -->

**The reason for the write,** as I read it. I did not measure it apart. With mine a synced write is on the server's own drives before it is answered. With virtax alone a flush is answered as soon as the storage server has the write. virtax's page on [writes and flushes](https://docs.virtax.dev/internals/storage#writes-and-flushes) says of it: "It waits neither for the worker's own disk nor for the pool." What one gets for it stands in `results/rented-2` and `results/rented-controls-2`: after three crashes of this server with my build 920 of 920 confirmed writes were on the disk, after three with virtax alone 0 of 1,044. Those three came 4 to 7 seconds after the first write. Another machine had written once a second for 50 seconds before one of them: the newest 20 of its 51 writes were gone, the older 31 were there. <!-- not a result here: they stand on the pages named -->

**The control** is the same build in two starts of the server, before and after the makers' build. It says how much two starts differ by themselves. A thing is called "slower" or "faster" only when it goes beyond that, and by 3 of 100 or more.

**All single times**, middle / the one that 99 of 100 do not pass / the worst:

| What was timed | `c-ours-1` | `c-makers` | `c-ours-2` |
|---|---|---|---|
| one question and its answer | 68.3 us / 165.8 us / 780.8 us | 67.6 us / 130.8 us / 285.3 us | 68.2 us / 136.5 us / 1.37 ms |
| one write of 4096 bytes, synced | 257.7 us / 411.7 us / 39.64 ms | 129.8 us / 235.9 us / 470.6 us | 227.6 us / 385.5 us / 42.79 ms |
| one start of a small program | 6.06 ms / 8.18 ms / 17.35 ms | 6.00 ms / 12.14 ms / 18.05 ms | 6.05 ms / 8.06 ms / 13.78 ms |
| the same start again, later in the turn | 6.05 ms / 10.95 ms / 17.82 ms | 5.97 ms / 10.14 ms / 17.63 ms | 6.05 ms / 11.22 ms / 17.72 ms |
| counting on one processor, one count | 19 ns / 19 ns / 19 ns | 19 ns / 20 ns / 20 ns | 19 ns / 20 ns / 20 ns |
| one time out of the machine and in again (`cpuid`) | 1.54 us / 1.57 us / 1.60 us | 1.45 us / 1.49 us / 1.54 us | 1.53 us / 1.57 us / 1.62 us |

**The longest writes** are not in the ratio, so here they are. Of 18,000 writes in each measurement, these took longer than a millisecond: 33 in `c-ours-1`, 0 in `c-makers`, 34 in `c-ours-2`. Longer than 10 milliseconds: 9 in `c-ours-1`, 0 in `c-makers`, 9 in `c-ours-2`. I did not look for the cause.

**How often a second a processor left the machine:**

| While | `c-ours-1` | `c-makers` | `c-ours-2` |
|---|---|---|---|
| nothing, at rest | 97 | 89 | 98 |
| one question and its answer | 43,502 | 31,128 | 45,052 |
| one write of 4096 bytes, synced | 56,650 | 83,264 | 62,572 |
| one start of a small program | 8,658 | 9,036 | 8,070 |
| the same start again, later in the turn | 13,702 | 11,921 | 14,385 |
| counting on one processor, one count | 3,094 | 3,085 | 3,099 |
| one time out of the machine and in again (`cpuid`) | 648,306 | 686,145 | 651,661 |

<!-- not a result: read out of the three `rows.jsonl` -->

**`cpuid`** measures my two hooks at entry and exit, and one exit in all. It does not measure all my hooks: others stand at functions of KVM that a `cpuid` mostly does not pass. "Without hooks" is the makers' build here. Before the measurement I had written down that I expect my build to be slower there, by 3 to 25 of 100.

**How it was made.** One server, one after the other: mine, the makers' virtax 0.1.19, mine again, with a restart between them. Six machines at a time, 40 turns, in each turn seven things for each machine, asked from another server over one connection. No turn is left out, and none broke off: 1,680 of 1,680 rows in each of the three.

**What it does not say.** The makers' build was measured in one start of the server only. It says nothing about other processors, about many machines at once, about many writes at once, or about a server that is a virtual computer itself. It says what the whole of my build costs, not which part of it: with mine, a machine's memory comes from the kept memory, its writes are on the server's drives before they are answered, the processors do not run the machines' interrupt controllers themselves, and 13,120 MiB of the server's 32 GiB are set aside: 10 GiB that are kept, and 2,880 MiB for the second Linux. (`before.md` said 10 GiB and left the second Linux out.) <!-- not a result: the server's own line, in `server.txt` -->

**Without the kept disk.** The storage server writes through to the drives only when it keeps disks (`write_through_if_kept` in `virtax/worker/storage/src/engine/engine.rs`). So without them I expect the write to cost less. What it costs then on this server was not measured, and it is no way to save the cost: without kept disks no machine is meant to go on after a crash. Two controls show what such a write is worth, one round each (`results/rented-controls-2`): without the kept disk 0 of 632 confirmed writes were on the drives after the crash (`d-no-disk`), and with it 158 of 158 (`d-no-capture`). The machine was lost in both. <!-- not a result: two rows of that page -->

**The files.** `c-ours-1/`, `c-makers/` and `c-ours-2/`: `rows.jsonl` has every single time and every count of the server's KVM, `server.txt` how the server stood before it. `number.txt` is what `python3 number.py c-ours-1/rows.jsonl c-makers/rows.jsonl c-ours-2/rows.jsonl` says. `facts.py` makes the numbers that other pages name, `facts.txt`. It was written after the measurement and takes its rule from `number.py`.
