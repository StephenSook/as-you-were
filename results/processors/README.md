# A crash while a processor of a machine is at a chosen place

KVM changes what it knows of a machine's processor in many small steps: it takes an interrupt from the machine's controller,
marks it as handed over, enters the machine, sees whether it arrived. A server can crash between any two of them. In these
rounds it does so on purpose at 17 such places, or while the processor that panics is itself at work on the machine's.

All of it was played on 24 December 2026, and the `offered` series on the 25th, with virtual test servers on an AMD EPYC 4345P,
never on a real server, and nothing on Intel. It is our own rig: `tests/rounds/cpu.sh` starts the machine, and virtax's own
services are switched off. The places stand in `tests/rounds/cpu/places`, what a round has to show in
`tests/rounds/cpu/count.py`.

## The newer build, `ac8be1ee6f`

| Series | Processors of the machine | What was played | How it ended |
|---|---|---|---|
| `one-1`, `one-2` | 1, busy | each of the 15 places twice | 30 RIGHT, 1 INCOMPLETE that was broken off, see below |
| `two-1`, `two-2` | 2, busy | each of the 15 places twice | 29 RIGHT, 1 WRONG |
| [`apart-1` to `apart-10`](../traps-below/README.md) | 2, busy | ten times where KVM has the timer's interrupt between its two lists, each processor of the test server on one of its own | 10 RIGHT |
| `loose` | 2, busy | the same five times more, with the test server's processors wherever Linux likes. Played after the ten, and only to look at | 5 RIGHT, and no trap was missed |
| `interrupt` | 1, busy | ten panics out of the server's own timer interrupt, on the processor that runs the machine | 10 RIGHT |

**The WRONG one** is `two-1/2-busy-at-entry-1`: the machine's program missed the traps of its breakpoint in one turn. It says so
from its line 335 on, and it had sent 379 lines when its server crashed. So they were missed before the crash. Everything that
came after it is right. It stays WRONG, and no round was played in its place. Such traps are lost
[below a test server](../traps-below/README.md) too, but whether these were is not proven.

**The one that was broken off** is `one-1/1-busy-at-back-2`. No crash came: the test's own module let a processor of the server
stand still, while another one waited for an answer from it, and the thread that was to panic never got its turn
(`unfinished.txt`). The module was repaired, and `one-2` has the place again.

**In the ten of `interrupt`** the second Linux says each time that the machine's registers were still in the processor that
panicked, and that they were saved as it did: `round: panicked` in `console.txt`.

**How long the machine stood still.** By its own clock 1.0 to 3.0 s lie between its last line before the crash and the next one
that it made, in the middle 1.5 s (`gap_ms`, 85 rounds of this build). `pause_ms` is no measure of it, because a line from before
the crash can arrive after it.

**After the comeback both processors of a machine share one of the server's.** The second Linux starts with `maxcpus=1`, and
nothing in this rig wakes the others, as `raise-next` does. So a machine with two processors does about half as much from then on
as before, in the middle of each series 0.45 to 0.56 of it. That its two processors run at the same moment after a crash is not
tested here.

## The controls

Each of them takes one thing away that our part saves, and has to be WRONG for just that reason.

| Series | What is taken away | How it ended |
|---|---|---|
| `timer-control` | the timer of processor 1 | 7 WRONG, 3 INCOMPLETE. The seven are as they have to be: that timer stands still. In the three it was not set at the crash, so there was nothing to take away |
| `notes-control-1`, `notes-control-2` | the note that the timer's interrupt was on its way | 6 WRONG as they have to be: the machine's timer stands still |
| `interrupt-control-1` to `-4` | the vector registers of the processor that panicked | 10 WRONG, 6 INCOMPLETE. The ten are as they have to be, each with "264 wrong". The six say nothing for or against |

**The six INCOMPLETE ones of `interrupt-control`.** In the four of `-1` and `-2` the machine's own kernel was at work at the panic, and the test said
"nothing was planted". That was false: the registers had been taken away, and in three of the four the machine's program found
them wrong. The test now says what it took and whether the kernel was at work. The four keep the verdict that they were given.
In two of `-3` the kernel was at work too, and the program found nothing wrong. A kernel can have put the registers of its
program away before, and then their loss does not show.

Each processor of the test server had one of its own in `apart-1` to `apart-10`, `timer-control` and `interrupt-control-4`.
Everywhere else its threads ran where Linux likes. That can cost a machine a trap below the test server, but not the registers or the note
that these controls take away.

`CONTROL-notes-at-gone` in `older-2` and `older-3` was meant as a control and is none. It dropped whatever interrupt was on
its way, often one of a device. When that is lost the next one makes it good, so the machine often went on. `cpu.sh` refuses
this kind now and asks for the timer's.

## The older build, `35828c8be2`

| Series | What was played | How it ended |
|---|---|---|
| `older-1` | five rounds each at no chosen place: 1 processor busy, 2 busy, 2 quiet | 13 RIGHT, 2 WRONG |
| `older-1` | five controls without the machine's clock | 5 WRONG as they have to be |
| `older-1` | five controls without the vector registers | 3 WRONG, 2 INCOMPLETE. The three are as they have to be |
| `older-1` | five controls without the timer of processor 1 | 1 RIGHT, 4 WRONG. Three of the four are as they have to be, one is silent |
| `older-2` | 13 places twice, 1 processor busy | 25 RIGHT, 1 WRONG |
| `older-2` | what was meant as a control and is none, see above, twice | 2 RIGHT |
| `older-3` | the two places of the timer's interrupt, five times each, 1 processor; one of them five times with 2 | 12 RIGHT, 3 WRONG |
| `older-3` | the control of the timer's note, five times | 5 WRONG: three because the timer stands still, two said nothing at all any more |
| `older-3` | what was meant as a control and is none, five times | 3 RIGHT, 2 WRONG |
| `trial-1`, `trial-2` | the first tries of the rounds at a place, see below | 3 RIGHT, 2 INCOMPLETE |

Five of the six WRONG ones are missed traps: three before the crash (`2-busy-3`, `2-quiet-1`, `1-busy-at-entry-1`) and two
after it (`2-busy-at-gone-timer-1` and `-2`). The control `CONTROL-registers-2`, one of the two INCOMPLETE ones, missed one
after its crash as well. [Another page](../traps-below/README.md) says more of these three. The sixth WRONG one is
`1-busy-at-gone-timer-5`: an alarm that was due while the machine stood still rang 57.5 ms after its first line, and 50 ms is
the most. Its cause is not known. It was not seen in any round of the newer build.

**Two controls left more open than they should.** `CONTROL-timer-2` came out RIGHT. A timer that has just rung is not set any
more, so perhaps there was none to take away. That is a guess: the test did not write it down then. Now it looks first, and a
round without a set timer is INCOMPLETE, as three of ten in `timer-control`. And a machine without a timer can fall silent altogether, as in
`CONTROL-timer-5`. Now the second Linux also reads what stands still in the memory of a silent machine.

## The end of an interrupt in the machine's memory, build `ee9d613b0`

A machine tells KVM when it has dealt with an interrupt. KVM can offer it to do so with a bit in its own memory, which spares a
way out of the guest. The bit lies in the machine's memory, which is kept. That it was offered stands in KVM, which is gone after
a crash. A machine that takes such an old offer tells a KVM that does not listen: the interrupt stays in service for ever, and
no other of its kind comes any more. So the crash module takes the bit back as the server dies (`virtax_crash_offer` in
`virtax/worker/kernel/c/crash.c`). These rounds crash the server at the two instructions between which the offer is made.

| Series | What was played | How it ended |
|---|---|---|
| `offered-1`, `offered-2` | the offer stands in both, or in the machine's memory alone; 1 and 2 processors, busy | 6 RIGHT |
| `offered-control` | the same four kinds, once each, and a module without the one line that takes the bit back | 4 WRONG |

**In the control** three machines still sent 8 or 9 lines, all within 0.2 s, and then nothing for the rest of the round, while
their monitor said that they ran. The fourth sent none. Nothing else says that a machine is lost there: no monitor ends, and the
second Linux finds nothing wrong. The two sides differ in `virtax_host.ko` alone, by their `where.txt`; `stand.ko` is built anew
from the same source for each series and has another sum each time. This is the difference:

    -	if (take_back)
    -		WRITE_ONCE(*byte, offer & ~1);

The build of the control is not in this history, so its tree (`40f4e38e0`) is not found here.

## What went before

`trial-1` and `trial-2` are the first tries of the rounds at a place, with the older build: three RIGHT, one in which no crash came
because the kernel lets no probe stand at that instruction, and one that was ended by hand. The place was moved to the next
instruction that says the same.

Thirty pairs of machines without a crash, on our build and on plain virtax, were planned, to say how many traps a machine
misses by itself. They were not played: [the test of where they are lost](../traps-below/README.md) answers that better.

## Count it again

    mkdir -p /tmp/processors/apart
    for pack in results/processors/*.tar.xz; do tar -xJf "$pack" -C /tmp/processors; done
    for pack in results/traps-below/after-a-crash/apart-*.tar.xz; do tar -xJf "$pack" -C /tmp/processors/apart; done
    export LC_ALL=C
    for series in /tmp/processors/*/; do
        basename "$series"
        python3 -I tests/rounds/cpu/count.py "$series"*-*/ | grep -v '^ '
    done

This is `count.txt`, and `tests/rounds/test_processors.py` compares the two. Without the `grep` each round also shows what was
measured in it. `bash tests/rounds/cpu.sh check <series>` also looks whether a file was changed since its SHA256SUMS were
made.

`where.txt` of a series has its server, its build and the tree of the test. `one-1` and the trials have none, because it is
written at the end, and their SHA256SUMS were made later. All other series have theirs from the end of the series.

| Commit with the tree of the test | Series |
|---|---|
| `0d4796947` | `older-1` |
| `e35fe1846` | `older-2` |
| `5946fcaf0` | `older-3` |
| `ae02f5774` | `notes-control-1`, and `one-1`, which was played right after it from the same tree |
| `c76bd181e` | `one-2`, `notes-control-2`, `two-1` |
| `3490bc889` | `two-2`, `interrupt`, `interrupt-control-1`, `interrupt-control-2` |
| `7da8ed140` | `interrupt-control-3` |
| `01ab594ef` | `interrupt-control-4`, `timer-control`, `apart-1` to `apart-10`, `loose` |
| `cf55d52b7` | `offered-1`, `offered-2`; `offered-control` is this without the two lines above |
| not recorded | `trial-1`, `trial-2` |

**What it does not say.** A test server has another KVM below it, a real server has none. A place was hit once or twice, not
often. The machine was small, with one or two processors and 256 MiB.
