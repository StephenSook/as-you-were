# Three more crashes of the rented server, with two machines beside the judged one

Played on 25 December 2026 as `before.md` says, which was public before the first order to crash, with the seeds of `order.txt`, the package and the judges of `what.txt`, and after the uncounted trials of `trials.txt`. All rounds that were ordered are here.

**What was done.** The build is 59704e324, the one before the release. It was installed on the server from its package with its own installer. Its own unit loaded the second Linux at each start. In each round three machines made with `vx` ran on the server. The first counted, wrote each number to its disk and answered a caller on another server, over connections that stayed open. It alone is judged. Then the running kernel was made to panic. The judges asked whether the same machine went on with the same connections, the same memory and every confirmed write.

| Round | Both judges | The caller heard nothing for | After the order to crash a new connection was answered in | Second machine, new connections | Third machine, one old connection | Its slowest answer | Its last answer after the order to crash | Its confirmed writes on the disk |
|---|---|---|---|---|---|---|---|---|
| b-1 | PASS | 1,931 ms <!-- fact: rented-2-silence-b-1 --> | 2,534 ms <!-- fact: rented-2-new-b-1 --> | WHOLE, 224 of 224 | WENT ON | 3.32 s | 613.2 s | 661 of 661 |
| b-2 | PASS | 2,029 ms <!-- fact: rented-2-silence-b-2 --> | 2,535 ms <!-- fact: rented-2-new-b-2 --> | WHOLE, 224 of 224 | WENT ON | 3.35 s | 613.2 s | 661 of 661 |
| b-3 | PASS | 2,019 ms <!-- fact: rented-2-silence-b-3 --> | 2,533 ms <!-- fact: rented-2-new-b-3 --> | WHOLE, 224 of 224 | WENT ON | 3.34 s | 615.5 s | 663 of 663 |

<!-- not a result: the last five columns are of the two uncounted machines, `deaf.txt`, `old.txt` and `old-connection/rows.jsonl` of each round -->

The seed of a round says who speaks first. In b-1 it was the caller: there are more writes, and the judges also measure how long a question waits later on, 58 ms at most. <!-- fact: rented-2-later-b-1 --> In b-2 and b-3 it was the machine.

In 3 of 3 crashes the machine went on. <!-- fact: rented-2-went-on-metal-59704e32-59704e32 --> All 920 writes that had been confirmed before the crashes were on the disk afterwards. <!-- fact: rented-2-confirmed-before-on-disk-metal-59704e32-59704e32 -->

**The second machine.** `tests/rounds/deaf.py` asked it over new connections alone, 224 in each round, 16 at a time for each of its two processors, until more than a minute after the crash. In all three rounds both processors counted on, each connection was answered, and it was the same start of the machine as before. So every processor and every queue of a machine went on here. It is not the judged machine, and `deaf.py` is not one of the judges.

**The third machine.** It was asked over one connection that was opened before the crash and never again, ten times a second, and each tenth question was a write that is on the disk before its answer. In all three rounds that connection was still answered 600 seconds after the comeback. Each had one long wait, the one of the comeback, and after it no answer took longer than 16.3 ms. The table has the time from that one question to its answer. <!-- not a result: `old-connection/rows.jsonl`, uncounted --> From the answer before it the caller heard nothing for 3,418 to 3,447 ms ([`longest-wait.txt`](longest-wait.txt)). <!-- fact: rented-2-longest-wait-third --> That one wait is longer than the silence of the judged machine. A Linux that gets no answer sends the question again after pauses that double, so likely the machine was back before the last pause was over. I did not record the packets of this connection.

**What each round shows beside the crash.** Without a crash the judges say PASS, and after a planned restart of the machine they say FAIL, as they must. The clock of the machine and the clock of the caller fit in each round (`clocks.txt`). A script of mine beside the judges says of each that it is of the named build and was played after its written order (`mine.txt`).

**One thing more than the plan asked for.** Ten pings were also made before each of the later rounds, more than the plan asked for; none of them was delayed.

**The script that plays a round** is `play.sh`, on the computer that starts the series. It is no judge and is not in this repository. It was changed between the rounds, only in what it does before the order to crash: the pings before each round after b-1, and a copy of the first of them as `line.txt` before b-3. Its SHA-256 was `f8013db8912a84c6eb868a994c4df7c33382f220965052f79b1de6fb9168c01f` in b-1, `e9fd5286e7ad1e8f0efd056f3ef3aa4b618951daa223e8b8eaf74c31b1a4366e` in b-2 and `1d0392d6a12a31e7ea9a6a8fd96153975529f83ad3b95e1effc377c641f9b3b7` in b-3. Before the controls one more line was changed, and `results/rented-controls-2` says why.

**What did not come back.** The graphics part inside the server's processor (PCI `1002:13c0`, driver `amdgpu`) has no driver in the second Linux. In each of the three rounds its driver writes "Fatal error during GPU init" and gives up (`console.txt`). I did not look for the cause. virtax gives its machines no graphics card, so none of them uses it. After the next ordinary start the driver has it again (`before.txt` of b-2 and b-3). The same line stands in the three consoles of `results/rented-1`, whose page does not say it.

**The controls.** They are in `results/rented-controls-2`: the same server, the same crash and the same three machines, and in each something is missing.

**After all eight** came the four crashes with eight machines that `before.md` names last. They are in `results/rented-traps-1`.

**What it does not show.** One server, one kind of processor (AMD EPYC 4245P), one kernel, small machines, a panic that was ordered. No hang, no lost power, no broken drive. The caller was in the same data centre. The server had been restarted before each round, so nothing here was old. Recording the console from outside costs about 0.15 s and is part of each time. <!-- not a result: one pair of trials, see before.md -->

**The files.** `log.txt` all steps with their time. `orders.jsonl` each order to crash, written before it. `again.txt` what both judges say today, from the files alone: `python3 tests/rounds/again.py results/rented-2`, with Linux and Go. `two-seconds.txt` what the seconds of silence were made of, made later from the same files: `python3 tests/rounds/two_seconds.py results/rented-2`, with Linux. `longest-wait.txt` how long the caller of the judged machine and the one of the third machine heard nothing at the longest, also made later from the same files: `python3 tests/rounds/longest_wait.py results/rented-2`. In each round: `judged/` what the caller wrote, byte for byte; `deaf.jsonl` each look at the second machine; `old-connection/` each answer of the third; `console.txt` what the server said on its serial port, recorded from outside; `before.txt` and `after.txt` the server's programs, drives, firewall and kept region; `raise-status.txt` that it said yes before the crash.

**What `verdict.json` is.** In each folder `judged/<n>-panic` it holds the first word of the caller's own program, from before the two judges read the files. After a crash that is `INCOMPLETE` with the reason `recovery_checks_pending`, or `FAIL` when another start of the machine answered (`guest_restarted`). The word of the judges is in `judged/rounds.jsonl` beside it, and in `again.txt` as they give it when they are asked again. A count that was written without a look at either judge comes to the same word for each round here: `python3 tests/second-count/count.py`.
