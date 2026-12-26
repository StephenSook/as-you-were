# A processor that stops too late

**In the build before the release, commit 59704e324, a machine can go on after a crash with a state that is made of two moments, and nothing
says so.** It takes a processor of the server that runs one of the machine's, does not hear the order to stop for a second, and
stops just while its machine is being written down. We found this on 25 December 2026 by reading our own code. Then we made it
happen on purpose, before the repair and after it, on the same day.

| Folder | What reads the state | Crashes | The machine |
|---|---|---|---|
| [`before`](before) | as in 59704e324 | 3 | went on in all three, as if all were well. In one of them its own Linux broke |
| [`after`](after) | with the check that was missing | 3 | refused in all three, with the number of the processor |
| [`ordinary.tar.xz`](ordinary.tar.xz) | with that check, and nothing is late | 20 | went on in all 20, none was refused |
| [`installed`](installed) | both, each as the installer puts it onto a server | 7 | with the check refused in all five crashes, in one of them for its missing registers. Without it taken for whole. One crash does not count |

The release, de53afe1b, has the check, and 59704e324 has not. The two builds with it that were installed here are those of commit
1ffdd662f and of commit 56b716047, and the release has the same check.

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

So this is about a processor that was in the machine and stops between step 2 and step 4. Which check catches which late stop:

| Such a processor stops | What refuses the machine | The reason that it gives | In 59704e324 |
|---|---|---|---|
| after the copying began, and before the look of step 4 is over | the new check: it compares the two times | "stopped only when the copying had begun" | no |
| after that look, and before the second Linux reads the answers | its registers are missing in the record | "its registers were in a processor that did not write them down" | yes |
| later, or not at all | the second Linux asks each processor's answer, and no machine of the server goes on | "did not answer the stop" | yes |

The second row holds because the module marks the machine's vector registers as "not in memory" before KVM gives the processor
the first of the machine's general registers. Only Linux's own saving of the vector registers takes the mark away, and KVM has put
the general registers back into memory before that. So a machine without the mark has its newest registers in memory, but for one
rare case that has nothing to do with a late stop ([limits](../../docs/LIMITS.md), "One thing that a machine's vector registers can
lose"). And such a late processor runs nothing more of the machine: the order to stop has waited for a second and comes before
anything else. We read this in our module and in KVM's source, upstream v7.0, and not in Ubuntu's changes to it. The second row was also
played, [once](#a-processor-that-stops-later-still).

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
`where.txt` in each folder has the sums, and the tree that the rest was built from. In `before` that is 59704e324 with the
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

## With an installed build

The rounds above ask our module, the monitor and the reader of the record, with a program of the test in place of the rest. So
they do not show what the owner of a server gets to see. For that we put three builds onto virtual test servers as
[INSTALL.md](../../docs/INSTALL.md) says, let virtax make the machine, and planted the same late stop.
`bash tests/rounds/late-release.sh <n> <folder>` plays such a round. What had to come out was
[written down before](installed/expected.txt), at 22:10:14 UTC. The first four rounds are from 22:14 to 22:33 UTC, one after
the other. Their two builds differ in `raise`, `raise-net`, `raise-next`, `raise-state` and `virtax-control`. Then came a later
build, and `l-1` and `l-2` were played once more with it, as `l-1b` and `l-2b`, from 23:08 to 23:11 UTC. That the same had to come out
was [written down before](installed/expected-again.txt) too. `u-1` is a round of its own, see below. The one of 56b716047 differs from that of 1ffdd662f in `raise`,
`raise-net` and `virtax-control`. The module, the monitor and the worker are the same in all three, byte for byte.

| Round | Commit | Machines of the server | What came | |
|---|---|---|---|---|
| `l-0` | 59704e324 | one, busy | INVALID | our test module did not notice the held processor, and crashed the server without a late stop |
| `l-0b` | 59704e324 | one, busy | WENT ON | taken for whole, although one processor's state was copied while that processor had not stopped |
| `l-1` | 1ffdd662f | one, busy | REFUSED | the server started in the usual way, and virtax started the machine again from its disk |
| `l-2` | 1ffdd662f | two | REFUSED | the one with the late processor alone. The other one went on |
| `l-1b` | 56b716047 | one, busy | REFUSED | as in `l-1` |
| `l-2b` | 56b716047 | two | REFUSED | as in `l-2` |
| `u-1` | 56b716047 | two | REFUSED | the processor stopped after the look. Refused for its missing registers. The other one went on |

The raw files in [`installed`](installed) name the commits of our tests by the ids that they had before they were published. In this repository `32a59765facd` is `b54f11b1a225`, `f3307a060957` is `c3ed4926f5f1`, `55d735a523ea` is `c9b1081b491d` and `6aaf9f04fadd` is `12526360b6c2`. The two of each pair differ only in the text of some pages.

**Without the check** (`l-0b`) processor 3 of the server stopped 1.789106 s after the copying had begun. The console of the second
Linux says:

<!-- l-0b -->
```
machine mch_58cbfba8efbcfe7bc722 goes on
```

Neither the console nor `vx machine get` says that a processor stopped too late. The machine answered as the same start as before.
We did not look for damage inside it.

**With the check** (`l-1`) the machine was the only one of its server:

<!-- l-1 -->
```
machine mch_e7210ecc763d3fcbaf0b does NOT go on: processor 1: the server's processor 3 stopped only when the copying had begun
```

After the server's start `vx machine get` gives the same reason, behind the words "started again from its disks". The first answer of
the new start came 16.6 s after the panic. No answer and no line on the machine's disk is of the old start and later than 4 s after
the panic.

**A refusal falls on one machine and not on all** (`l-2`). Processor 3 stopped 1.788188 s after the copying had begun, and the second Linux
stayed:

<!-- l-2 -->
```
machine mch_b11095349de583a4ec3e does NOT go on: processor 1: the server's processor 3 stopped only when the copying had begun
machine mch_e1b9fb424275a4b95793 goes on
```

A caller had one open connection to the second machine, and asked it for a value that is only in its memory. It got 172 answers before
the panic and 493 later than 4 s after it, all of them right, all from one start, and the connection stayed open. The longest time
without an answer was 6.6 s. Part of that is planted: Linux waits a second for the late processor, and our test holds the
crashing one until the late one has stopped. The refused machine is not started from its disk by itself then. `vx machine get`
says why, and that a person has to stop it first.

**Once more with the later build** (`l-1b`, `l-2b`). The console and `vx machine get` gave the same reason both times. In `l-1b` the first
answer of the new start came 14.4 s after the panic. In `l-2b` processor 3 stopped 1.788996 s after the copying had begun. The other
machine gave 163 answers before the panic and 493 later than 4 s after it, all of them right, all from one start and over one
connection. The longest time without an answer was again 6.6 s.

### A processor that stops later still

In the rounds above our test holds the crashing processor until the late one has stopped. In `u-1` it does not, and processor 3 gets its
time back after 1450 ms and not after 3000. So it stopped 0.238442 s after the copying had begun. The look was over by then, and the
second Linux had not read the answers yet. It read them, found that all 4 processors had stopped, and refused the machine all the same:

<!-- u-1 -->
```
machine mch_39e313bae40ea73ddfea does NOT go on: processor 1: its registers were in a processor that did not write them down
machine mch_d8629b78707ee6ae0d84 goes on
```

`vx machine get` gives the same reason. The other machine gave 170 answers before the panic and 487 later than 4 s after it, all of them
right, all from one start and over one connection. What had to come out was [written down before](installed/expected-unseen.txt), and it
came so. This is one crash of one plant, on a virtual server.

Three things to know when you read the files:

- **Why `l-0` missed the held processor is not known.** Afterwards the same module, without its panic, saw it in 26 of 26 tries. The
  round now holds the processor again until there is a crash.
- `tests/rounds/stops.py` reads in the second Linux when each processor had stopped. In `l-0b` it gave the late one a number below 0, but
  ended with 0, and [we had expected 1](installed/expected.txt). In `l-2` it ended with 3. Since `l-2b` it ends with 1.
- The times that the machine wrote onto its own disk are those of its own clock. In `l-1` that was about 0.7 s behind the
  caller's before the crash.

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
without a crash too, but five of twenty is more than before: of the 87 older rounds that page counts, 9 missed some before
their crash. Only 5 of the 87 had a quiet machine, and 1 of these did, so there is little to compare the quiet ones with. What
ran beside the 87 was not written down. Beside these twenty another build ran on the other half of the computer. **We do not
explain it.** The module, the monitor and the worker, which hold a machine before a crash, are those of the release byte for
byte.

## What this does not show

- **How often it happens.** Every late stop here is planted, and three crashes, one of them with an Oops, are no rate. With an
  installed build that has the check each of the two rounds was played twice, once with each build. Without it one round counts.
- **That it never happened to us before.** We know of no other round that has it, and for part of them we can say why. The
  second Linux writes down how long ago the stop was ordered. When one processor does not answer, Linux alone waits
  1000 ms. In the 22 kept crashes of our rented real servers it is 785 to 959 ms, so no processor was late there. For our
  virtual test servers this number decides nothing. An [older test](../stop-check/README.md) had a late stop on purpose, but no
  machine of virtax ran in it.
- **A real server with a late stop.** There a processor would have to hang for a second, in its firmware for example.
- **A server whose time counters differ from one processor to the next.** A machine that is well can be refused there, and
  `raise status` does not say so ([limits](../../docs/LIMITS.md)).
- **A processor that stands still in the middle of saving the vector registers.** One instruction does that, and nothing in Linux
  interrupts it. But a virtual server whose computer has swapped a part of the server's memory out can stop there until that part is
  back. If that took a second, just in a crash, the mark could be gone although not all is in memory. We have not seen it, did not try it,
  and cannot exclude it.
- **Why exactly that Linux broke.** Its processor 1 jumped to address 0. That fits a stack that is newer than the registers. We did
  not follow it step by step.
- A server with an Intel processor.
