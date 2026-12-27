# Traps of a hardware breakpoint that a machine misses

Does a machine on our build miss more of them than one on plain virtax? 32 runs, 16 with each: `ours-1` to `ours-16` with
the build of `35828c8be2ca0dca2aee1b3dc7f6003c5fa35fec`, `plain-1` to `plain-16` with virtax 0.1.19 as published. No crash in
any of them.

**How it was played.** `tests/rounds/traps.sh` on two test servers of `tests/qemu/server.sh`, on an AMD EPYC 4345P, on 24 December
2026. The two runs with the same number went at the same time. After the eighth the two servers changed their builds. In each
run a machine with two processors made 1,300 busy and 1,300 quiet turns, and counted after each turn how often it had written
a watched word and how often it had trapped.

**What it says.** No difference was seen, and one of more than 2.4 in 1,000 busy turns would have shown:

    python3 tests/rounds/traps.py sum results/traps/ours-*/traps.txt -- results/traps/plain-*/traps.txt

In the mean of the runs our build missed something in 5.0 of 1,000 busy turns, and plain virtax in 5.3. The true difference
lies between 3.0 fewer and 2.4 more, at 95 of 100. So our module may still add a little.

Losses come in clusters, and one run differs from the next by more than the two builds do. That is why a run counts as one
number. An earlier pair of runs had shown our build far worse, by a rule that took each turn for itself. It did not come
again, and it is not in here.

**What it does not say.** What the cause is. Both servers were virtual computers, so another KVM lay below theirs (`a hypervisor
below this server` in `where.txt`). On a real server nothing was counted, and nothing on Intel.
