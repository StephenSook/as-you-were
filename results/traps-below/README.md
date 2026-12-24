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

In `after-a-crash` are ten rounds of our build `ac8be1ee6f` with two busy processors and a crash, each processor of the test
server on a processor of its own (`apart-1` to `apart-10`; `apart.txt` inside each round has where the threads were allowed to
run, before and after). No trap was missed in them, neither before the crash nor after it. Five more of the same rounds were
played afterwards with loose threads (`loose` in [results/processors](../processors/README.md)). None was missed there
either. Five are too few to say that this build misses none with loose threads.

`loose-1` to `loose-3` are three rounds of the older build `35828c8be2` with loose threads. After the comeback each missed
some traps in one turn: 34 of 74,438 after 259 ms, 17 of 50,505 after 401 ms, 1 of 80,262 after 387 ms. In 38 rounds of that
build a machine with two processors went on, and these are all that missed some after it. Four of the 38 missed some before
the crash. Whether the three have the cause from above is not proven. `loose-3` was meant as a control for something else, in
which nothing had been planted.

The machine says in each of its lines how often it has missed something until then, `bad_traps` in a round's `far.txt`. From
these lines come the last two of `count.txt`.

**What it does not say.** Holding the threads apart also changes the timing. It could hide a fault of ours that only shows with
loose ones. On a real server, where no KVM lies below, nothing was counted yet, and nothing on Intel.
