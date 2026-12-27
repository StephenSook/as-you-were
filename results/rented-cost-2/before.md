# Plan of a second measurement of what a machine costs, written down before it is made

This page is a plan. It says nothing about what comes out. Nothing crashes in it. What comes out is shown as it is, also when we are slower.

**What is new beside `results/rented-cost-1`.** That page put a machine that is kept beside one of plain virtax, and nothing in between. So it could not say which part of the price is the keeping. The rules in `tests/rounds/bench-rules.json` name five arms. This measurement gives three of them a number on a real server.

| arm | what it is here | measured |
|---|---|---|
| stock | plain virtax 0.1.19, as its makers publish it | yes |
| sync | our build, and a machine that is not kept. Its writes are on the server's drives before they are answered | yes |
| keep | our build, and a machine that is kept | yes |
| strict | "The strict mode is meant to, and it is not finished: nothing opens its gate by itself yet, and no receiver outside looks at the owner numbers" (`docs/LIMITS.md`) | not built, so not measured |
| no_hold | "No worker closes that gate yet: a machine with the label `recovery=strict` alone runs without it" (`docs/HOLD.md`) | not built, so not measured |

**What "sync" is not.** It is not plain virtax with one change. The machine that is not kept runs on the same installation of ours. So its memory comes from the same region, the processors do not run the machines' interrupt controllers themselves, and the same memory is set aside. Only the keeping is off: the worker that starts it has no `VIRTAX_KEEP_MACHINES`. So "keep" divided by "sync" says what keeping one machine costs, and "sync" divided by "stock" says what all the rest of our build costs.

**The order.** Four measurements on the server of `results/rented-4`, each after a restart of its own:

| name | machines | virtax |
|---|---|---|
| `t-ours-1` | three that are not kept (N1 to N3) and three that are (K1 to K3), at the same time | ours |
| `t-ours-2` | the same | ours |
| `t-stock-1` | six (P1 to P6) | plain |
| `t-stock-2` | six | plain |

Plain virtax is last, because the crashes of `results/rented-6` need our build before. So ours does not stand on both sides of theirs, as it did in the first measurement. A drift of the hours would look like a difference between the builds. The two starts of each build show how large such a drift is within that build, and nothing here shows more.

**The machines and the work** are those of `results/rented-cost-1/before.md`: 2 processors and 512 MiB each, forty turns, seven things in each turn, six of which have a time. Within each measurement the machines take turns, and the order changes with the turns. The two programs are the same files: `inside.py` in the machine and `measure.py` on the server that asks.

**How the numbers are made.** `number.py` beside this page does it, and it was fixed before the first measurement. It uses the values, the means and the lots of the first one. Three numbers for each of the six things: sync / stock, keep / stock and keep / sync. Above 1 the first one is slower. The bounds are what 99 of 100 lots stay in. A thing is called "slower" or "faster" only when three things are so: the bounds leave out 1; they leave out the control of each arm in that number, which is its first start divided by its second; and the number is 3 of 100 or more away from 1. Everything else is "not seen", with its bounds.

The program was tried on the rows of `results/rented-cost-1`. There the six machines of ours were alike. They were split into two times three in all 20 ways, and one half was called "not kept". In 0 of the 120 numbers for keep / sync it saw a difference. <!-- not a result: a trial of the program on rows that are public already -->

The way was tried once with two turns, on the server and with the build before this one. Only that all six machines answered was looked at. Those rows are not used.

**What we expect, written down before.** Writes are slower than plain virtax in both arms of ours, about as in the first measurement, and the instruction `cpuid` by some hundredths. Between kept and not kept we expect no difference that is seen.

**What else is told.** Each measurement with its times, also one that breaks off. None is made again. No turn is left out.

**What it does not say.** One server, one kind of processor, six machines that take turns, one write at a time. It does not say which of our changes costs what in "sync".
