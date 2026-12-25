# Three crashes of a rented server, one after the other

Played on 24 December 2026 as `before.md` says, which was public before the first order to crash, with the seeds of `order.txt`, the release and judges of `what.txt`, and after the uncounted trials of `trials.txt`. All rounds that were ordered are here.

**What was done.** The release was installed on the server from its package with its own installer. Its own unit loaded the second Linux at each start. In each round a machine made with `vx` counted, wrote each number to its disk and answered a caller on another server, over connections that stayed open. Then the running kernel was made to panic. The judges asked whether the same machine went on with the same connections, the same memory and every confirmed write.

| Round | Both judges | The caller heard nothing for | Longest wait after that |
|---|---|---|---|
| r-1 | PASS | 2,130 ms <!-- fact: rented-1-silence-r-1 --> | 43 ms <!-- fact: rented-1-later-r-1 --> |
| r-2 | PASS | 2,155 ms <!-- fact: rented-1-silence-r-2 --> | 44 ms <!-- fact: rented-1-later-r-2 --> |
| r-3 | PASS | 3,405 ms <!-- fact: rented-1-silence-r-3 --> | 56 ms <!-- fact: rented-1-later-r-3 --> |

In 3 of 3 crashes the machine went on. <!-- fact: rented-1-went-on-metal-35828c8b-35828c8b --> All 1,849 writes that had been confirmed before the crashes were on the disk afterwards. <!-- fact: rented-1-confirmed-before-on-disk-metal-35828c8b-35828c8b -->

**Why r-3 is longer.** A ping every 20 ms got no answer for 1,933 ms in r-3, and for 2,142 and 2,160 ms in the other two. <!-- not a result: the uncounted second ruler, log.txt --> In r-3 the server was back sooner than in both of them. The caller's TCP had just waited longer before it sent its packet once more. The table keeps what the caller heard, because that is what counts for it.

**What each round shows beside the crash.** Without a crash the judges say PASS, and after a planned restart of the machine they say FAIL, as they must. The clock of the machine and the clock of the caller fit in each round (`clocks-again.txt`).

**A line in `log.txt` that is wrong.** It says of r-2 and r-3 "CLOCKS DO NOT FIT: this round is INCOMPLETE". Our script looked for the folders of the first round in each of them, found none, and took that for a no. `clocks-again.txt` is the same program with the right folders. The line stays where it is.

**The controls.** They are in `results/rented-controls-1`: the same server, the same crash, and in each something is missing.

**What it does not show.** One server, one kind of processor (AMD EPYC 4245P), one kernel, one small machine, a panic that was ordered. No hang, no lost power, no broken drive. The caller was in the same data centre. The server had been restarted before each round, so nothing here was old; `results/metal/storage-memory` tells of a server that had worked for hours. Recording the console from outside costs about 0.15 s and is part of each time. <!-- not a result: one pair of trials, see before.md -->

**The files.** `log.txt` all steps with their time. `orders.jsonl` each order to crash, written before it. `again.txt` what both judges say today, from the files alone: `python3 tests/rounds/again.py results/rented-1`, with Linux and Go. In each round: `judged/` what the caller wrote, byte for byte; `console.txt` what the server said on its serial port, recorded from outside; `before.txt` and `after.txt` the server's programs, drives, firewall and kept region; `raise-status.txt` that it said yes before; `kept.txt` the steps of the comeback; `second-ruler.txt` the ping; `back.txt` the way back; `figures.txt` the times worked out. Addresses, hardware addresses and names have a word in their place. The whole journals of the server are left out.
