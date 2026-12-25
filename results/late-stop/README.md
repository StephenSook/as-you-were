# A processor that stops too late

**In the release, commit 59704e324, a machine can go on after a crash with a state that is made of two moments, and nothing
says so.** It takes a processor of the server that runs one of the machine's, does not hear the order to stop for a second, and
stops just while its machine is being written down. We found this on 25 December 2026 by reading our own code. Then we made it
happen on purpose, before the repair and after it, on the same day.

| Folder | What reads the state | Crashes | The machine |
|---|---|---|---|
| [`before`](before) | as in the release | 3 | went on in all three, as if all were well. In one of them its own Linux broke |
| [`after`](after) | with the check that was missing | 3 | refused in all three, with the number of the processor |
| [`ordinary.tar.xz`](ordinary.tar.xz) | with that check, and nothing is late | 20 | went on in all 20, none was refused |

The check is not in the release 59704e324.

## How it comes about

1. When Linux crashes it orders all other processors to stop, and waits one second for them. After that it goes on without
   those that gave no answer.
2. Then virtax's module, with our changes, copies the state of each machine into kept memory. The general registers it takes
   from KVM, as they were when the machine last left its processor.
3. A late processor stops now. Until this moment its machine may have run on, and may have written into its own memory. It
   writes the vector registers down as they are now.
4. The module looks which processors have written their registers down, finds this one too, and calls the record whole.
5. The second Linux asked only whether each processor had stopped, and not when. So the machine goes on with the general
   registers of one moment, and with vector registers and memory of a later one.

A processor that was in the machine and stops later than step 4, or not at all, was no danger: the release refuses such a
machine already, because the vector registers are missing.

## What we did

`bash tests/rounds/cpu.sh run <n> <folder> 3 2-busy-late` plays such a series on a virtual test server with four processors.
Its machine has two, both busy, each on a processor of the server of its own.

- **The late processor.** `tests/rounds/cpu/hold.py` holds back the thread that runs processor 3 of the test server, for 3 s, from
  outside. That is what a busy computer does to a virtual server when it leaves one of its processors out.
- **The crash.** A module of the test, `tests/rounds/cpu/late`, sees that processor 3 gives no answer for 0.2 s, and lets
  processor 0 panic.
- **The moment is planted too.** The same module holds the crashing processor between step 2 and step 4 until the late one has
  stopped, for 5 s at the most. Without that the late one would have to come within the time that the writing-down takes. We
  have not measured how long that is.

The module of the kernel, the monitor and the worker are byte for byte the same in both folders, those of the release.
`where.txt` in each folder has the sums, and the tree that the rest was built from. In `before` that is the release with the
new test and nothing else. In `after` it has the check, and five other new refusals of `raise arm` and its neighbours that do
not touch this one.

## Before the repair

Processor 3 stopped 1.790811, 1.791481 and 1.786940 s after the copying had begun. All three machines went on.

In `2-busy-late-3` the machine's own Linux broke right after the comeback, on its processor 1. That is the one whose processor of
the server had been late:

```
[    7.732070] BUG: kernel NULL pointer dereference, address: 0000000000000000
[    7.740449] #PF: supervisor instruction fetch in kernel mode
[    7.743374] #PF: error_code(0x0010) - not-present page
[    7.757062] Oops: Oops: 0010 [#1] SMP NOPTI
[    7.760362] CPU: 1 UID: 0 PID: 68 Comm: root Not tainted 6.18.66 #1 PREEMPT(voluntary)
[    7.764854] RIP: 0010:0x0
```

The program on that processor did nothing more until the end of the round. The one on the other processor went on.

The judge of these rounds complains about more in all three: too much time charged to the machine's programs, and four traps of a
breakpoint missed in `2-busy-late-1`. We do not count that here. The machine's processor had also stood still before the crash,
which the test does itself, and [such traps are lost on this test server without any crash](../traps-below/README.md).

## After the repair

The module writes down its time counter right before it begins to copy, and each processor writes down its own when it stops. Both
numbers were in the record all the time, and nothing compared them. Now `raise-state` does. In the three rounds of `after`
processor 3 stopped 1.788730, 1.786769 and 1.787238 s after the copying had begun, and each time the second Linux said:

```
processor 1: the server's processor 3 stopped only when the copying had begun
```

No such machine went on. Here it was the only one of its server, so the server then started in the usual way.

## Does it refuse a machine that is well?

Twenty ordinary crashes with the same build as in `after`, ten with a busy machine and ten with a quiet one. No machine was
refused, and all twenty went on. The last of the server's other processors had stopped 1015.2 to 1034.3 us before the copying
began.

It is always about a millisecond because of the way Linux waits: it looks whether all have stopped, waits 1 ms, and looks again.
All of them stopped within that first wait here. One that stops in time, but only after some milliseconds, can come much
closer to the copying. The order still holds then: each processor reads its counter before it says that it has stopped, and
the one that crashed reads its own after it has heard that from all of them.

**No tolerance is built in.** It would let a processor through that stopped just after the copying began, and here a thousand
microseconds lie between the two numbers.

**Five of the twenty are WRONG in our own count,** and for one reason alone: the machine's program missed traps of its
breakpoint, ten times in all. Each of the ten lies before the crash, and none after it. They stay WRONG: `2-busy-2`,
`2-quiet-3`, `2-quiet-7`, `2-quiet-8` and `2-quiet-10`. [Such traps are lost below this test server](../traps-below/README.md)
without a crash too, but five of twenty is more than before. On record are 97 more rounds of this rig with such a machine and
with loose threads, and 9 of them missed some before their crash. Of the quiet ones only 5 are among the 97, and 1 of these
did, so there is little to compare with. What ran beside those 97 was not written down. Beside these twenty another build ran
on the other half of the computer. **We do not explain it.** The module, the monitor and the worker, which hold a machine before
a crash, are those of the release byte for byte.

## What this does not show

- **How often it happens.** All six are planted, and three crashes, one of them with an Oops, are no rate.
- **That it never happened to us before.** We know of no other round that has it, and for part of them we can say why. The
  second Linux writes down how long ago the stop was ordered. When one processor does not answer, Linux alone waits
  1000 ms. In the 17 kept crashes of our rented real servers it is 785 to 959 ms, so no processor was late there. For our
  virtual test servers this number decides nothing. An [older test](../stop-check/README.md) had a late stop on purpose, but no
  machine of virtax ran in it.
- **A real server with a late stop.** There a processor would have to hang for a second, in its firmware for example.
- **A server whose time counters differ from one processor to the next.** A machine that is well can be refused there, and
  `raise status` does not say so ([limits](../../docs/LIMITS.md)).
- **Why exactly that Linux broke.** Its processor 1 jumped to address 0. That fits a stack that is newer than the registers. We did
  not follow it step by step.
- A server with an Intel processor.
