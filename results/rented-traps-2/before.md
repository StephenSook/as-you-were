# Plan of one crash of the same rented server with eight machines on it, written down before it

This page is a plan. It says nothing about how the crash ends. `what.txt` names the release, the commit of the test and the SHA-256 of its two files. Both are committed before the first crash of `results/rented-3`, and the plan of that series is in the same commit.

**What is asked.** In `results/rented-3` three machines run on the server, and one of them is judged. Here eight run at once. How many of the eight go on? And does a processor of a machine that went on miss anything from the crash on?

**What is played.** It is the server of `results/rented-3` with the same release, after its three rounds. `tests/rounds/traps-crash.sh` makes eight machines, one after the other. Each has two processors, 512 MiB, a disk and a network of its own. In each, both processors write to a watched word again and again, and Linux in the machine has to trap at every single write (a hardware breakpoint). `tests/rounds/traps.py` does this in 10,000 turns of about 13 ms on each processor. After each turn it compares how often it wrote with how often it trapped, and it keeps the time at which it stood still for the longest. When all eight are protected, the server's Linux is made to panic (sysrq c). That has to be within 25 s of the first order to make a machine, or no crash is ordered. The eight are left alone for 180 s after the first login that the server answers again. Then each is asked for its file, for up to 600 s.

**The rule for "went on".** `traps.py across` of the commit in `what.txt` decides it, for each machine by itself. A machine went on when all three are so for both of its processors:

1. The file is there and whole. It holds 10,000 turns of each kind.
2. The longest standstill holds the moment of the crash. The second Linux writes that moment down, in whole seconds.
3. At least 650 turns came after it.

A machine that was started again cannot fulfil this, because all of its turns would begin after the crash. Of a machine that went on, the test says RIGHT (nothing missed from the crash on) or WRONG (something missed). Whatever else it says is INCOMPLETE. Here a machine that is INCOMPLETE counts as one that did not go on, whatever the reason is.

**What is told beside it, in any case.**

- For each machine that went on: how many traps it missed from the crash on, of how many, on which processor, in which turn, and how long after the comeback. What it missed before the crash is told apart from that.
- How long each processor stood still.
- The number of machines that went on never stands alone. The number of those that missed something stands in the same sentence. A machine that missed a trap did go on, and it is not a whole success.

**What we know of missed traps before it.** On our virtual test servers such traps are lost without a crash too, and also with virtax alone (`results/traps`, `results/traps-below`). After a crash, machines with two processors missed some in 5 of 88 rounds there. We do not know the cause, and it may be ours. The count is in `results/traps-below/README.md` on the branch `wip/traps-paused`. At that rate all eight machines of a crash would miss nothing in about 63 of 100 such crashes, and in about 37 of 100 at least one would miss something. <!-- not a result: 83 of 88 to the power of 8 --> There is no virtual computer below this server, so the rate here can be another one. If a machine misses something, that is told and not explained away by this paragraph. If none does, that does not show that a crash with our build can never cost a trap.

**How many.** One crash. It counts from the moment in which its order is written down (`begun.txt`), and it is shown whatever it says. It is not made again, and none is added. If it ends because of our own script, and not because of the server, it is called "not valid, our script", and it is not replaced. A call that stops before the order has crashed nothing: it is named with its reason, its files are kept, and the call may be made again.

**The place of this crash among all.** At most five crashes of this server are ordered with this build, one after the other: `first-3` (uncounted), `e-1`, `e-2`, `e-3` (all in `results/rented-3`), and then this one. Any of them that breaks off after its order is one of the five.

**When it is not played.** It is named as not played, with the reason, when one of these is so:

- The try without a crash (below) did not end as it has to.
- One of the three rounds of `results/rented-3` is not whole.
- Something that has to be so before the order is not so (below), and it cannot be put right without a change of the release.
- Five crashes were ordered before it, because `first-3` broke off and was ordered a second time.
- It is later than 28 December 2026, 07:00 UTC.

**A try before all crashes.** After this page is public and before `first-3`, the same eight machines are made once without a crash. They count to the end and are taken away. A line that we write ourselves stands in for the second Linux's line, so that the test goes its whole way. No crash came, so it has to say of each of the eight that it stood still at another time. `trials.txt` of `results/rented-3` names this try with its end, and with the traps that were missed in it.

**What has to be so before the order.** The script checks it and orders no crash if it is not so:

1. The four programs of virtax and the five of As You Were are byte for byte those of the release's package.
2. `raise status` says yes, and a second Linux is loaded.
3. No machine is there, and the two drives are equal and not being compared.
4. The two files of the test on the server are byte for byte those of the commit in `what.txt`.
5. Ten pings from the computer that starts the crash go to the server and back, and the recording of its serial port runs.
6. The server's own watchdog counts down from 15 minutes. A server that hangs would then start again by itself. Its driver is loaded before, and the server's own unit has loaded the second Linux anew since then.

**What one crash can show.** The eight machines go through the same crash together. So this is one crash and not eight rounds, and it gives no rate. A page may say how many of eight machines went on in one ordered crash of this server with this build. It says nothing about other servers, about larger machines, or about a crash that was not ordered.

**Who has no word here.** The two judges of `results/rented-3` do not look at this crash, and it changes no word of theirs.

**What is not played.** With the build before this one there were four such crashes (`results/rented-traps-1`), and in one of them some writes were left out on purpose, to see that the test finds them. That control is not played again. The two files of the test are the same as then. The raw files of those four are published with the release and are not public yet, so this page gives no result of them, and no rule here rests on them.
