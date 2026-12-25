# Four crashes of the rented server with eight machines, and what their processors missed

Played on 25 December 2026, after the eight crashes of `results/rented-2` and `results/rented-controls-2`, on the same server with the same release. `results/rented-2/before.md` has the plan, and it was public before the first of them. Another question than there: not whether a caller is answered, but whether a processor of a machine misses anything when its server crashes.

**What was done.** Eight machines at once, each with two processors. In each, both processors write to a watched word again and again, and Linux in the machine has to trap at every single write (a hardware breakpoint). After each turn the machine compares how often it wrote with how often it trapped. The server's Linux was made to panic while all of them counted. They were left alone for 180 s after the comeback, and then each was asked.

| Crash | Ordered (UTC) | Machines that went on | Each processor stood still for | In its turn, of 10,000 | Machines that missed nothing | Left out on purpose |
|---|---|---|---|---|---|---|
| across-1 | 18:57:32 | 8 of 8 | 2.048 to 2.064 s | 202 to 637 | 8 of 8 | nothing |
| across-2 | 19:06:51 | 8 of 8 | 2.007 to 2.224 s | 217 to 651 | 8 of 8 | nothing |
| across-3 | 19:16:03 | 8 of 8 | 2.042 to 2.061 s | 188 to 608 | 8 of 8 | nothing |
| across-planted | 19:25:37 | 8 of 8 | 2.029 to 2.048 s | 165 to 586 | 7 of 8 | the 4 planted ones, machine 8, turn 4000 |

<!-- not a result: read out of `machines/*/traps.txt` and `begun.txt` of each crash -->

In 3 plain crashes 24 of 24 machines went on and missed nothing. <!-- fact: rented-traps-1-whole --> The longest standstill of a processor was 2.22 seconds. <!-- fact: rented-traps-1-still -->

**The fourth is the control.** In turn 4000 of the last machine, long after the comeback, four writes were left out on purpose: one by each of its two processors in the busy part, and one by each in the quiet part. The answer had to name these four and no other, and it did (`across-planted/end.txt`). So the program sees a single trap that is missing among the 91 or the 22 of one part of a turn.

**How long they counted on.** The crash came in the first tenth of the turns, and a turn takes about 13 ms. So each processor counted for almost two minutes after the comeback. <!-- not a result: 10,000 turns less those before the crash -->

**One call stopped before its order.** `across-1-1798225018` in `not-begun/` is the first call of `across-1`, at 18:52:57 UTC. The server had been restarted by hand before it, so the driver of its own watchdog was not loaded. Our script loaded it, and got no yes from `raise status` any more, so it ordered no crash. No machine was made. The second Linux had been loaded without knowing that watchdog. `raise status` says so in that state, as we saw before `across-3`: "the watchdog of sp5100_tco came only after the second Linux was loaded". Four minutes later the second Linux had been loaded anew, and the same call was made again without a change. Before each of the other three we loaded the driver first and waited for that. `docs/LIMITS.md` says what this means for a server.

**What it does not show.** One server, one kind of processor (AMD EPYC 4245P), small machines, a panic that was ordered. Traps of a hardware breakpoint are one thing that a processor can miss. On virtual test servers such traps are lost without a crash too, also with virtax alone (`results/traps`, `results/traps-below`). There is no virtual computer below this server. That none was missed here does not decide whether a crash with our build can cost one: on the test servers 5 of 88 rounds lost some after a crash, and at that rate 24 machines would lose none in about 25 of 100 such series. The eight machines of one crash also went through it together, so they count for less than 24 separate rounds. <!-- not a result: 83 of 88 to the power of 24 -->

**The files.** For each crash: `machines/1` to `8` with what each machine wrote on its own disk (`traps.txt`) and what the test made of it (`said.txt`); `machines/wake.jsonl` what the second Linux wrote of its comeback; `end.txt` the whole answer; `console.txt` the server's serial port, recorded from outside; `raise-status.txt` and `before.txt` how the server stood. The test is `tests/rounds/traps-crash.sh` with `tests/rounds/traps.py`, as in our commit b3edf1035: the named build has the test for one machine only. `python3 tests/rounds/traps.py across <traps.txt> <utc of wake.jsonl>` says again what a machine missed.
