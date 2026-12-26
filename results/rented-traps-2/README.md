# One crash of the rented server with eight machines, with the build that is handed in

Played on 26 December 2026 as `before.md` says, which was public before it, after the three crashes of `results/rented-3` and on the same server with the same release, de53afe1b. Another question than there: not whether a caller is answered, but how many of eight machines go on together, and whether a processor of one that went on misses anything.

**What was done.** Eight machines at once, each with two processors and 512 MiB. In each, both processors write to a watched word again and again, and Linux in the machine has to trap at every single write (a hardware breakpoint). After each turn the machine compares how often it wrote with how often it trapped. The server's Linux was made to panic while all of them counted. They were left alone for 180 s after the comeback, and then each was asked.

| Crash | Ordered (UTC) | Machines that went on | Each processor stood still for | In its turn, of 10,000 | Machines that missed nothing from the crash on |
|---|---|---|---|---|---|
| eight | 10:52:23 | 8 of 8 | 1.911 to 1.927 s | 146 to 580 | 8 of 8 |

<!-- not a result: read out of `end.txt`, `word.txt` and `begun.txt` -->

After the crash 8 of 8 machines went on, and none of the 8 missed a trap from the crash on. <!-- fact: rented-traps-2-went-on, rented-traps-2-whole --> The longest standstill of a processor was 1.93 seconds. <!-- fact: rented-traps-2-still --> Before the crash none had missed one either.

**The memory of that server.** It has 32 GiB. 8,192 MiB are the kept region, 8,018 MiB of them for the pages of machines. 2,048 MiB are the kept disk, and 2,880 MiB are for the second Linux. The eight machines were promised 4,096 MiB, and 903 MiB of that were in use when the server crashed. <!-- not a result: the server's settings, and what virtax's module says in `eight/memory.txt` --> The test makes no machine if less than 1,024 MiB of the region would stay free.

**What it does not show.** One crash of one server, one kind of processor (AMD EPYC 4245P), small machines, a panic that was ordered. The eight machines went through it together, so they count for less than eight separate rounds, and they give no rate. That none was missed here does not decide whether a crash with our build can cost a trap: `before.md` names the rate that we saw on virtual servers, and at that rate all eight would miss nothing in about 63 of 100 such crashes. <!-- not a result: 83 of 88 to the power of 8 --> The control in which writes were left out on purpose was played with the build before this one and the same two files of the test (`results/rented-traps-1`).

**The try without a crash** of `before.md` was made before all crashes with this build. `results/rented-3/trials.txt` has it under `eight`.

**The files.** In `eight/`: `machines/1` to `8` with what each machine wrote on its own disk (`traps.txt`) and what the test made of it on the server (`said.txt`); `machines/wake.jsonl` what the second Linux wrote of its comeback; `word.txt` the same files read once more on another computer; `end.txt` the whole answer; `memory.txt` the lines on memory from the journal; `console.txt` the server's serial port, recorded from outside; `raise-status.txt` and `before.txt` how the server stood. The test is `tests/rounds/traps-crash.sh` with `tests/rounds/traps.py`, as in the commit that `what.txt` names. `python3 tests/rounds/traps.py across <traps.txt> <utc of wake.jsonl>` says again what a machine missed.
