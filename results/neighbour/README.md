# A strict machine goes on with a neighbour, in the rig

**This part is not in the hand-in build, and it does not run on a server by itself yet.** It is shown in a rig, with no worker and no cluster. The code is on the branch `wip/door2`.

What was shown: on one rented computer with three virtual servers, a small machine went on with a neighbour after a vote of two of three, once after its server stood still and once after its server's power was cut. The caller kept its address and its connection. Three wrong ways were tried in the same trial, and each was found or refused. What was not shown: a worker or a cluster that does this, separate servers, a disk in use, a machine of a user, a time, and a second takeover.

## The trial

24 December 2026, AMD EPYC 4345P, QEMU 8.2.2. Three virtual servers on this one computer, with 2 processors each and Linux 7.0.0-56-generic. No worker and no cluster of virtax runs on them. The file `virtax-worker` in the log is there for its storage server.

A small machine runs on the first server. Its memory is saved into the memory of the other two. Then the first server stands still, or its power is cut. The second server asks for the vote, gets two of three, and goes on with the machine. The caller on the computer outside keeps its address and the connection that it had.

## One run of each kind

`door2/tests/live/run.sh <parts> 67 68 69 early early alone changed take-over off`, 16:11 UTC. `trial.txt` has the whole log. The colours and the three addresses of the virtual servers are taken out.

| Round | What is done | What has to happen | Seen |
|---|---|---|---|
| early, twice | one answer is let out without an agreed save | the check has to find it | found, twice |
| alone | the neighbour does not get a second voice | it must not start the machine | refused by name, nothing started |
| changed | one bit of the saved memory changes after the vote | the machine must not start | refused by name, nothing started |
| take-over | the first server stands still and comes back later | the machine answers from the neighbour, and the old server is refused | it did |
| off | the first server's power is cut | the machine answers from the neighbour | it did |

In the round with the power cut the machine answered questions 1 to 3 from the first server with the counts 1 to 3, and questions 4 to 7 from the second one with the counts 4 to 7. The number that the machine drew at its own start was the same before and after. In the round take-over the count goes from 2 to 4 before the first server stands still, because a caller on that server itself asked in between.

## The rounds of the day

`rounds.tsv` has the 112 rounds of this trial that have a log, from 10:40 UTC on, each with its result and the error that the log gives. The program and the trial changed in between, so they are no series of one build.

| Rounds with the power cut | Rounds | Passed |
|---|---|---|
| ordinary ones that reached the takeover, before the repair of the trial | 57 | 53 |
| an ordinary one that ended before it (`r5-live-9`) | 1 | 0 |
| with saves held back on purpose | 2 | 2 |
| with a wrong hardware address on the old server on purpose | 4 | 0 |
| with the repaired trial | 1 | 1 |

- In each of the 4 ordinary rounds that did not pass, one answer after the takeover did not arrive. For one of them (`r5-rec3-18`) the reason is known: the trial had given the old server's network card a wrong hardware address, the machine went on sending to that one, and Linux on the neighbour dropped the packet. Made on purpose, the same fault loses the answer in 4 of 4 rounds. For the other 3 the reason is not shown.
- The trial now sets the address again and refuses to start with a wrong one. One round with the power cut has run since. That is not enough to say that the fault is gone.
- `r5-live-9` said once that an answer had left before its save was agreed. A situation that raises the same alarm falsely was made on purpose. The bytes of that round itself are gone, so it was not cleared up.
- Up to `r5-live-15` the check for such answers could miss them, because the saves filled its socket. The rounds `early` that failed show that. Only the rounds from `r5-live-16` on say something about it, and in them it found no other answer than the ones let out on purpose.
- The rounds `r5-live-1` to `r5-live-3`, `r5-live-7`, `r5-live-8` and `r5-live-10` ended with errors of the trial's own programs.

## The tests of the rules

GitHub run [51662273172](https://github.com/StephenSook/as-you-were/actions/runs/51662273172) on the code `0105d04dd`, 27 of 27 jobs green. `tests.txt` has each test program's result and each planted fault with the test that found it.

| What ran | Result |
|---|---|
| the library of virtax's cluster, without its raft part | 947 passed, 0 failed, 7 left out |
| its raft part | 90 passed, 0 failed, 4 left out |
| the rules of the rescue | 52 passed, 0 failed |
| the vote, the saves and the pool | 59 passed, 0 failed |
| planted faults in the rules of the rescue | 89 of 89 turned a test red |
| planted faults in the vote, the saves and the pool | 70 of 70 turned a test red |

- A planted fault breaks one rule alone. For each one a test turns red with only that rule broken. In the run on `0b861be27` 5 of the 70 in the vote still had an explanation in place of a test. They have tests of their own now.
- Two runs before this one were green in all 27 jobs too: [51656269019](https://github.com/StephenSook/as-you-were/actions/runs/51656269019) on `0b861be27` with 74 planted faults in the rules of the rescue, and [51658735180](https://github.com/StephenSook/as-you-were/actions/runs/51658735180) on `b58dc5f87` with 85. The number grew because each repair brought faults of its own.
- The tests that are left out are virtax's own, marked so by virtax.
- `answering`, virtax's own tests with a time limit: 7 of 7 passed in 5 of 5 GitHub runs and 7 of 7 on the rented computer. On a PC under Windows, in its Linux, 5 of 7 passed, and 2 did not finish within the two minutes that the test allows. The limit was not changed.
- These are tests of the rules, in one program. They start no virtual machine.

## What two readers found in the rules

Both readers are AI models and no person. One came from outside this build. The other did not, so it does not count as an outside reader. What they found was compared with the code before anything was changed.

| Reading | What it said | What became of it |
|---|---|---|
| first, outside reader | 3 faults, 2 of them high | 2 repaired, 1 open |
| second, outside reader | 7 faults, 5 of them high | 3 repaired, 4 open |
| second, the other reader | a stop that locks a machine out, a hibernation that cannot be called off | both repaired |
| third, outside reader, only those repairs | 3 faults in the rules, 2 of them high | 3 repaired |
| fourth, outside reader, only those repairs | 3 faults, 1 of them high | 2 repaired, 1 open |

Each repaired fault was red in a test before its repair. Three of the high ones came in through repairs of the readings before. No reader found an order in which two runs are both told that the machine is theirs. The repairs after the fourth reading have had no other reader.

Four of the outside reader's findings from the second reading stay open:

1. The same Linux takes its own machine back after another server had claimed it. A late word from before, that the machine stopped, then ends the new run in the record.
2. A creation that is delivered a second time, after the machine was removed, makes a machine that begins with the same owner number.
3. A claim that comes late from a Linux that has ended is still accepted. The Linux that runs can claim again under the next number.
4. A worker program can get the same number as the one before it when the server's clock stands further back after a restart. The cluster then takes its reports for those of the Linux before.

One from the first reading stays open: two builds of this branch with different rules can read the same log and end with different records, so a cluster has to use one build. And one from the fourth: when a person stops a strict machine in the moment after its start, an ask for a place in the pool that comes after the stop is refused, and the machine's write gets the answer that the pool is full.

All six were followed step by step in the code. No test and no trial has shown them. To close the numbered ones takes the worker's part, which does not send claims yet, or a new field in the record. `docs/LIMITS.md` has each of them.

## What this does not show

- A worker or a cluster of virtax that does it. The trial's own program starts both monitors by hand. No worker sends a claim, and no cluster decides in the trial.
- Separate servers. All three are virtual ones on one computer, and the saves travel over SSH.
- A disk with something on it. The machine's disk is blank and is never written.
- A machine of a user. This one is a small program that answers questions and counts them.
- A time. The log says how long each step took, but each is one round on a busy computer.
- That no answer leaves too early. The check found none in these rounds, and that is no proof.
- A second takeover after the first.

`docs/LIMITS.md` has the whole list.
