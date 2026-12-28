# What keeping a machine costs, apart from the rest of my build

Measured on 27 December 2026 as [`before.md`](before.md) says, which was public before the first measurement, with its rule and its order. Nothing crashes here. [`results/rented-cost-1`](../rented-cost-1/README.md) said what my build costs beside plain virtax. This page says which part of that is the keeping.

**What came out.**

- **A synced write costs about 1.7 times as much as with plain virtax, and the keeping is not the reason.** It is 1.716 times for a machine of my build that is not kept, and 1.748 times for one that is. <!-- fact: rented-cost-2-write-sync-stock, rented-cost-2-write-keep-stock --> Between the two the rule sees no difference (1.019). <!-- fact: rented-cost-2-write-keep-sync --> In the middle a write took 128 microseconds with plain virtax, 222 not kept and 227 kept. <!-- fact: rented-cost-2-write-stock-us, rented-cost-2-write-sync-us, rented-cost-2-write-keep-us -->
- **Keeping makes one way out of the machine and in again (`cpuid`) slower, by 4 of 100.** Kept against not kept it is 1.043. <!-- fact: rented-cost-2-exit-keep-sync --> Against plain virtax a kept machine is at 1.058, and one that is not kept at 1.014, which the rule does not call slower. <!-- fact: rented-cost-2-exit-keep-stock, rented-cost-2-exit-sync-stock -->
- **I had expected something else.** `before.md` says that I expect no difference between kept and not kept. For `cpuid` that was wrong. I did not look for the cause.
- In the other four things the rule sees no difference in any of the three numbers. That is not "no cost": the bounds say how large one could still be.

Above 1 the first one is slower. In brackets is what 99 of 100 of the draws are in.

| What was timed | sync / stock | keep / stock | keep / sync |
|---|---|---|---|
| one question and its answer | 1.015 (0.945 to 1.103), not seen | 1.014 (0.957 to 1.081), not seen | 1.000 (0.920 to 1.079), not seen |
| one write of 4096 bytes, synced | 1.716 (1.682 to 1.753), slower | 1.748 (1.715 to 1.782), slower | 1.019 (1.004 to 1.032), not seen |
| one start of a small program | 1.005 (0.998 to 1.013), not seen | 1.007 (1.001 to 1.013), not seen | 1.002 (0.994 to 1.009), not seen |
| the same start again, later in the turn | 1.010 (1.006 to 1.014), not seen | 1.014 (1.010 to 1.018), not seen | 1.004 (0.999 to 1.009), not seen |
| counting on one processor, one count | 0.998 (0.991 to 1.004), not seen | 1.011 (0.996 to 1.027), not seen | 1.012 (0.998 to 1.027), not seen |
| one time out of the machine and in again (`cpuid`) | 1.014 (1.011 to 1.017), not seen | 1.058 (1.053 to 1.063), slower | 1.043 (1.037 to 1.049), slower |

<!-- not a result: `number.txt`, made by `number.py` out of the four `rows.jsonl` -->

In five of these numbers the bounds leave out 1 and the rule still says "not seen": the write in keep / sync, the start in keep / stock, the start again in sync / stock and in keep / stock, and `cpuid` in sync / stock. There may be a small difference in each. It is under the 3 of 100 that the rule asks for.

**The three arms.**

- **stock:** plain virtax 0.1.19, as its makers publish it.
- **sync:** my build, and a machine that is not kept. This is not plain virtax with one change. Its memory comes from the same region as that of a kept one, the processors do not run the machines' interrupt controllers themselves, and the same memory is set aside.
- **keep:** my build, and a machine that is kept.

**Two arms of `tests/rounds/bench-rules.json` have no number:**

| arm | |
|---|---|
| strict | Not built, so not measured. "The strict mode is meant to, and it is not finished: nothing opens its gate by itself yet, and no receiver outside looks at the owner numbers" (`docs/LIMITS.md`) |
| no_hold | Not built, so not measured. "No worker closes that gate yet: a machine with the label `recovery=strict` alone runs without it" (`docs/HOLD.md`) |

**The controls,** each arm's first start of the server divided by its second:

| What was timed | stock | sync | keep |
|---|---|---|---|
| one question and its answer | 0.973 | 0.960 | 1.087 |
| one write of 4096 bytes, synced | 0.989 | 1.002 | 1.001 |
| one start of a small program | 1.005 | 1.001 | 1.000 |
| the same start again, later in the turn | 1.002 | 1.000 | 0.999 |
| counting on one processor, one count | 0.998 | 1.001 | 1.022 |
| one time out of the machine and in again (`cpuid`) | 1.000 | 1.000 | 1.000 |

<!-- not a result: the controls in number.txt -->

**All single times in microseconds,** middle / the one that 99 of 100 do not pass / the worst:

| What was timed | stock | sync | keep |
|---|---|---|---|
| one question and its answer | 67.23 / 135.51 / 344.58 | 67.95 / 136.20 / 623.12 | 69.24 / 133.85 / 306.65 |
| one write of 4096 bytes, synced | 127.58 / 238.36 / 3,316.12 | 221.82 / 368.42 / 38,186.27 | 226.62 / 375.85 / 39,100.12 |
| one start of a small program | 6,010.73 / 8,407.75 / 17,924.98 | 6,037.97 / 9,822.31 / 18,029.84 | 6,070.13 / 8,089.74 / 17,173.80 |
| the same start again, later in the turn | 5,980.16 / 10,565.61 / 17,580.57 | 6,039.95 / 11,979.55 / 18,035.94 | 6,070.08 / 10,909.64 / 18,435.41 |
| one time out of the machine and in again (`cpuid`) | 1.46 / 1.49 / 1.64 | 1.47 / 1.51 / 1.58 | 1.55 / 1.58 / 1.64 |

<!-- not a result: `python3 facts.py tables`, out of the four rows.jsonl -->

The longest writes are not in the ratio. Longer than a millisecond took 3 of 36,000 writes with plain virtax, 30 of 18,000 not kept and 23 of 18,000 kept. <!-- fact: rented-cost-2-write-stock-over-1-ms, rented-cost-2-write-sync-over-1-ms, rented-cost-2-write-keep-over-1-ms --> The worst took 38 and 39 milliseconds in the two arms of my build. I did not look for the cause.

**How it was made.** Four measurements on one server, each after a restart: my build, my build, plain, plain. Six machines at a time, 40 turns, seven things for each machine in each turn, asked from another server over one connection. With my build three machines that are not kept and three that are took turns within the same start of the server. No turn is left out and none broke off: 1,680 of 1,680 rows in each of the four. <!-- not a result: the lines of the four rows.jsonl --> The script that goes through the order stopped by itself after the first measurement, because a login had read the rest of its list. It was put right and went on with the second one 20 seconds later. No measurement was made again.

**What it does not say.** My build came first and plain virtax last, so a drift of the hours would look like a difference between the builds. The controls show how much two starts of the same build differ, and nothing here shows more. One server, one kind of processor, one write at a time. It does not say which of my changes costs what in "sync".

**The files.** `t-ours-1/`, `t-ours-2/`, `t-stock-1/` and `t-stock-2/`: `rows.jsonl` has every single time and every count of the server's KVM, `server.txt` how the server stood before it. In `rows.jsonl` the machines N1 to N3 are not kept, K1 to K3 are kept, P1 to P6 are of plain virtax. `number.txt` is what `python3 number.py t-ours-1/rows.jsonl t-ours-2/rows.jsonl t-stock-1/rows.jsonl t-stock-2/rows.jsonl` says, and `facts.txt` what `facts.py` says. `facts.py` was written after the measurement and takes its rule from `number.py`.
