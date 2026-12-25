# Where a machine's missed traps are lost

A machine on a virtual test server misses some traps of a hardware breakpoint, with our build and with plain virtax alike
([results/traps](../traps/README.md)). Are they lost in our part, in virtax, or below the server? Two servers with virtax 0.1.19 as
published, and nothing of ours, on 24 December 2026, on an AMD EPYC 4345P. No crash.

Both servers ran the same test at the same time, five times in each of three ways. The ways differ only in where the threads
of the servers' processors may run on the real server:

| The threads | Busy turns of 1,300 in which something was missed | Quiet turns of 1,300 |
|---|---|---|
| loose, where Linux likes | 2, 1, 9, 11, 3, 10, 0, 0, 0, 0 | 0, 0, 0, 1, 0, 0, 0, 0, 0, 0 |
| each on a processor of its own | 0 in all ten | 0 in all ten |
| moved every 20 ms to where the other server has just run | 12, 17, 10, 13, 10, 10, 8, 9, 16, 15 | 4, 1, 4, 4, 4, 2, 2, 1, 6, 3 |

    python3 tests/rounds/below.py count results/traps-below    # counts it again, as in count.txt
    bash tests/rounds/below.sh 2 <new folder> 5                # plays it again

So where the threads run on the real server decides it. Nothing inside the two servers was different.

**What we read.** In the KVM of the real server, in Linux 6.18.66 and in the tag v7.0. When a server enters its own machine,
`arch/x86/kvm/svm/nested.c` loads which breakpoints are on, but not their addresses. `vcpu_enter_guest` in
`arch/x86/kvm/x86.c` loads the addresses only while a mark says so, and `svm_sync_dirty_debug_regs` in
`arch/x86/kvm/svm/svm.c` has cleared that mark. So the addresses are right only as long as the thread stays where it is and
no other machine with breakpoints used that processor. The real server runs 7.0.0-56 of Ubuntu. What Ubuntu changes on top of
v7.0 was not read, and the KVM was not changed to try it. The reading fits what was seen. It is not proven.

## After a crash

**With loose threads machines with two processors missed some after the crash in 5 of 88 rounds.** These are all rounds on
record here in which such a machine went on. We do not know the cause, and it may be ours.

| Round | Build | What was missed | After the comeback |
|---|---|---|---|
| `loose-1` | `35828c8be2` | 34 of the 91 of one turn | 259 ms |
| `loose-3` | `35828c8be2` | 1 of 91 | 387 ms |
| `loose-2` | `35828c8be2` | 17 of 91 | 401 ms |
| `whole-1` | `cbbba1cea8` | 24 of 91 | 220 to 407 ms, see below |
| [`2-busy-1`](../crash-controls-1/2-busy-1) | tree `d07d88864c` | 48 in three turns | from 6,077 ms on |

**`whole-1` is the newest, and it is WRONG.** The other rounds are of our own rig, with virtax's own services switched off.
In this one they ran, with `raise-first` and `raise-next`, and `tests/rounds/traps-crash.sh` made a machine of 10,000 turns.
Processor 1 missed the 24 in busy turn 963, and the server had crashed in turn 940. Nothing was missed before, and nothing
in the 9,037 turns after it. The machine tells its turns and not the time. A turn has a rest of 10 ms, and 22 of them lie
between the two, so it was 220 ms at the least. If a turn took no longer then than on average until the server was stopped,
it was 407 ms at the most.

**What speaks against chance.** Before their crash 9 of the 87 rounds of our own rig missed something, in 533 seconds, and
after it 4 of them in 1,047 seconds. So altogether it is not more frequent after a crash. But at the pace of before, 0.6 of
the 87 would be expected in the first 407 ms, and it was three. We chose this stretch of time after we had seen it, so that
says less than it seems to.

**What we know of that moment.** In the four rounds of our own rig virtax's worker does not start after the comeback, and no
other processor of the server is woken. So neither can be the cause there. We found nothing of ours that touches the
machine's breakpoints then: `virtax-vmm` sets them once, before the machine goes on. Whether the real server moves the
threads at that moment, which loses traps without a crash as well, was not measured.

**Held apart.** In `apart-1` to `apart-10` each processor of the test server had a processor of its own, before the crash
and after it (`apart.txt` in each round). No trap was missed in them, nor in the nine rounds of `timer-control` that went
on. That does not show that it helps after a crash: at 5 of 88, nineteen rounds would miss none in a third of all cases
anyway. It also changes the timing, and could hide a fault of ours that only shows with loose threads.

The first three are also in [results/processors](../processors/README.md), under the names that stand in them. `loose-3` was
meant as a control for something else, in which nothing had been planted. `whole-1.txt` says what was played, and that one
line is left out of its `console.txt`. In a round of our own rig the machine says in each line how often it has missed
something until then, `bad_traps` in `far.txt`. From these lines, and from the turns of `whole-1`, comes the end of
`count.txt`.

**Three machines at once.** `at-once/three-2` was a try of `tests/rounds/traps-crash.sh`, whether it can judge several machines
over one crash. It had one server with four processors and loose threads, three machines with two busy processors each, and
one planted loss. All three went on, and the answer named the planted turn, turn 3000 of machine 3. But all three also missed
some that were not planted, so it is WRONG for all three:

| | Turns | Something missed |
|---|---|---|
| before the crash | 9,456 | 61 |
| from the crash on | 38,544 | 5, the first 6,936 ms after the comeback |

So it was rarer after the crash than before it. That is one round, with loose threads, and the cause is not proven. More
machines than processors share a server here, and before the crash the last ones were still being made while the first ones
counted. That is why it is not one of the 88 above, which had one machine each. The attempt before it, `three-1`, got no
server for want of the internet, and so no crash. It says nothing.

## A pause without a crash

**After none of 120 pauses a trap was missed. But none was left out on purpose in this round, and nothing was missed in its
other turns either. So the round itself does not show that a loss would have been seen in this setting.** The question was
whether a pause is enough, without a crash and without anything of ours. By the rule below the answer is no: it takes the
crash or our part, and it may be ours. It is one round, [`paused-2`](paused-2), on 25 December 2026, on the same kind of
processor as above.

**A second round shows that a loss is seen there.** [`paused-planted`](paused-planted) is the same, but the machine left out
one write after every 30th pause, on both processors. All four pauses were named, and nothing else was missed. It is a control
and does not count for the answer. It also shows why a pause may not be enough: a reader on the real server looked every
millisecond where the thread of the test server ran. In these six minutes it moved 105 times, and 9 of these were within 407 ms
after one of the 120 pauses. A trap is lost below a test server when its thread moves. In `paused-2` this was not written down.

`tests/rounds/paused.sh` makes one test server with virtax as published. It runs on one processor, which both processors of
the machine share, as in our own rig after a crash, and its thread is loose. virtax takes no machine with more processors
than its server has. So the first call ended before there was a machine and before any pause, and it says nothing. Since
then the server has two processors until the machine runs, and one is switched off before the first pause. When the two
threads of the machine's processors are not both on the one that is left, at the beginning and at the end, there is no
answer. The monitor of the machine is stopped 120 times for 1.3 s. What counts is after how many of these pauses the machine
misses something within 407 ms.

    python3 tests/rounds/traps.py paused results/traps-below/paused-2/traps.txt results/traps-below/paused-2/ran.txt
    python3 tests/rounds/below.py paused results/traps-below/paused-planted
    bash tests/rounds/paused.sh 2 <new folder>    # plays it again, and with PLANTED=30 the control

This was written down before the round was played:

| Pauses with a loss | What we say then |
|---|---|
| 4 or more | A pause is enough. The losses soon after a crash need neither the crash nor anything of ours. |
| none | A pause is not enough. It takes the crash or our part, and it may be ours. |
| 1 to 3 | Nothing. It is not played again for another number. |

The two limits come from the numbers above. After a crash 4 of the 88 missed something in these 407 ms. If the pause alone
does that, 5.5 of 120 are to be expected, none in 0.4 of 100 such tests, and four or more in 80 of 100. At the pace of before
the crashes it would be 0.8 of 120, and four or more in 1 of 100. <!-- not a result: a rule from before the round -->

Both threads were on the one processor that was left, at the beginning and at the end, and both had run in between. A server
after a crash of our own rig starts with one processor, and this one had a second until its machine ran.

## Is it the move to another processor?

Written down on 25 December 2026, before any of it was played. A trap is lost below a test server when its thread moves to
another processor of the real server (the first table on this page). Does that happen just after a comeback, and is it enough?

**First the moves.** Ten crashes of a test server with loose threads and our build, by `LOOSE=1 tests/rounds/cpu.sh`, each with
one machine with two busy processors. Every millisecond a reader on the real server looks where the thread runs that carries
the server after the crash. What counts is in how many of the ten it moves within 407 ms after the machine's first word.

| Rounds with a move | What we say then |
|---|---|
| none or 1 | The moves are out. It takes the crash or our part, and it may be ours. The second test is not played. |
| 2 or more | Nothing yet. The second test is played. |

**Then what a move does.** `MOVED=1 tests/rounds/paused.sh`: the same test as above, with virtax as published and without a
crash, but the thread is moved to the next processor every 5 ms for 407 ms after each of the 120 pauses. That gives the share
of moves that lose something. With the moves of the first test it says in how many of 88 rounds the moves alone would lose
something so soon. Four were seen.

| To be expected of 88 | What we say then |
|---|---|
| 4 or more | The moves are enough. They lose traps on virtax alone and without a crash, and they happen at that moment. So what was seen needs nothing of ours. That each of the four came from a move is not shown. |
| 1.4 to 4 | Nothing. The moves fit, but fewer are to be expected than were seen. |
| less than 1.4 | The moves are not enough. It takes the crash or our part, and it may be ours. |

Where 1.4 are to be expected, four or more come in 5 of 100 cases. No round is played again for another number. A machine that
does not go on after its crash is named and not counted, and fewer than eight that go on give no answer.
<!-- not a result: a rule for tests that are not played yet -->

**What was not counted here.** A real server, where no KVM lies below, and anything on Intel.
