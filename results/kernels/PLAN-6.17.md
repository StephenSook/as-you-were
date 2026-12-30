# Ubuntu's 6.17.0-42-generic: what is fixed before the first crash on it

Written on 27 December 2026, before anything was crashed on this kernel. Corrected twice on the same day, both times before any crash on it, by what a server with this kernel had shown without a crash:

- At 04:26 UTC: our reader stopped there. That is point 5 of what was known, and the second repair. The form before had the SHA-256 `8614bb77a4d959c47d506537c40294108bc2a33e8895037c3afbd2cd20a16689`.
- At 05:22 UTC: five registers would have been lost without a word. That is point 6 and the third repair. The machine of the tests leaves these five alone, and the round `refused-617` was added, in which it does not. The form before had the SHA-256 `3ed6f6973c83bd8cf687bfaa2dfd2253d62901e797c450696a8f27b2f22cd840`.

The SHA-256 of this form stands on the page of the results. [The first plan](PLAN.md) ordered no crash on it and wanted a list of its own for one: this is that list.

virtax tests its kernel module on two kernels of Ubuntu, 7.0.0-44-generic and this one.

## What was known before

1. virtax's module with our part in it compiles and loads there, by the release's own package.
2. The kernel names every place that we read.
3. Without a row in the table the server says no: "the state of a machine was never read on Linux 6.17.0-42-generic".
4. By reading both sources, one value has another source there: the rights of protection keys, PKRU. On 7.0 a machine's PKRU is in the server's processor from before the entry until KVM has looked why the machine stopped. On 6.17 it is there only between the two instructions that shut the processor's interrupts out and let them in again, the NMI too. So at a crash it is in KVM's own field, unless the few instructions between those two are what crashes. Our reader looked for it where 7.0 has it, and would have taken the server's own value for the machine's.
5. On 7.0 our reader asks whether KVM's switch `enable_mediated_pmu` is off, because with it a machine can have the server's own performance counters. The KVM of 6.17 cannot do that and has no such switch, so the file with its value is missing. The reader took the missing file for a fault, and no machine was protected there, also with the row in the table.
6. The KVM of 7.0 lists DEBUGCTL and the four registers in which a processor notes its last branches as part of a machine's state, and takes them back. The KVM of 6.17 does not list them, and has no way to take the last four back. Our reader gives a machine what KVM lists. So a machine with a value there would have gone on with 0, and nothing would have said so. virtax's own save asks KVM for the same list.

## The three repairs

The reader now asks the kernel which of two functions it has: `kvm_load_guest_pkru`, as on 7.0, or `kvm_load_guest_xsave_state`, as on 6.17. With the second it takes PKRU from KVM's field at every step. A kernel with both or with neither is refused. What it writes down on the two builds of 7.0 is the same as before, byte for byte: seen by writing it with the reader before and after the change, from the files of these kernels.

A switch that is missing is now right in one case alone: when the kernel does not have the function `kvm_mediated_pmu_load` either. A missing switch beside that function is refused, and so is a switch without it. On 7.0 nothing changes: the switch is there, and it has to be off.

A machine with a value in one of the five registers is refused by name on a kernel whose KVM does not list them, as one with shadow stacks is. A machine that never used them has 0 there and goes on. On 7.0 nothing changes: all five are listed.

## What is played

virtax's own programs, its module and our other programs are those of the crashes on 7.0.0-44-generic: the build 6db2bdf1b09a. The tests and the sources of the rig are those of 3ab04ec26798, with which those crashes were played, and with five changes on them: the three repairs, the row of this build in the table of `raise/state/src/kernels.rs` and in `raise/install/preflight.sh`, and the places in this KVM at which a machine's processor can be made to stand (`tests/rounds/cpu/places-6.17`), and the machine without a Linux, which leaves the five registers alone on such a kernel. So it holds the other 75 of the 80 that it holds on 7.0. The server is a virtual one with QEMU 8.2.2, on the computer with an AMD EPYC 4345P.

| Series, in this order | Seeds | What | Rounds |
|---|---|---|---:|
| `trial-617` | 600 | `tests/rounds/cpu.sh`: `1-odd`, not counted | 1 |
| `control-617` | 640 | `1-odd-at-entry`, **with the row and without the repair for PKRU** | 1 |
| `refused-617` | 641 | `1-odd-unlisted`: the machine holds all 80, the five among them | 1 |
| `places-617` | 601 to 611 | `CONTROL-odd`, `1-odd`, `1-odd-nmi`, `1-odd-at-entry`, `1-odd-at-left`, `1-odd-at-told`, `1-odd-at-back`, `1-odd-at-interrupt`, `1-odd-calls`, `1-busy-nmi`, `2-busy`, once each | 11 |
| `installed-617-trial` | drawn by the test | `tests/rounds/run.py --suite A --takeover`, everything installed by the release's own installer, not counted | 1 |
| `installed-617-1` to `-3` | drawn by the test | the same, one new start of the server for each | 3 |

## What counts as right

- **`control-617` has to be WRONG, and to name PKRU and no other register.** If it is right, these rounds cannot see the one value that we know to be at another place. Then nothing more is played and the build stays refused.
- **In `refused-617` the machine must not go on,** and the second Linux has to say why, with the words "it has a value in the register" and the number of one of the five. If it goes on, or stays away for another reason, nothing more is played and the build stays refused.
- **`CONTROL-odd` has to be WRONG** and to name every register that the machine holds.
- **The other 10 rounds of `places-617` have to be RIGHT.** `count.py` decides from the raw files, by the rules of [the plan of those rounds](../registers/PLAN.md).
- **All 3 installed crashes have to PASS**, from `judge.py` and from `recheck.go`, which was written apart from it. In each of them the round without a crash has to be `no_crash_continuous`, and the one in which the machine is started again has to FAIL as `guest_restarted`. Their machine has a usual Linux. If that one had a value in one of the five registers, it would be refused, the crash would not pass, and the build would stay refused.

One wrong round, whatever it is, and the build stays refused: no further round is played until it is known why. That goes for the trials too.

A round of `places-617` that is INCOMPLETE or INVALID is shown with its reason and played again once at the end, with the next free seed from 612 on, as `replays-617`. The same goes for the two rounds that come before them, but at once, because what follows hangs on them: `control-617` with the seed 642 as `control-617-again`, and `refused-617` with the seed 643 as `refused-617-again`. One of the installed crashes that says nothing is played again once, as `installed-617-4`. A series whose server stops before its first crash is begun once more on a new server, with the same seeds. A place that has no right round at the end is named on the page as not tried.

## What follows

- **All of it is as written above:** the row goes into the table, with the number of crashes on the page. The release that is handed out next is another build. So it gets one crash of its own on this kernel, by the five points of [its plan for 7.0.0-44](PLAN-JOINED.md), with this kernel's name in the place of that one, as `joined-617-1`. Until then the pages say with which build this kernel was crashed.
- **Otherwise** the build is not in the table, and the page says what came out.

## What these rounds cannot show

What [the first plan](PLAN.md) says of 7.0.0-44-generic goes for this one too: 15 crashes are no rate, there is one kind of processor, and the server is itself a virtual one. The registers of shadow stacks are not tried on it: the KVM of 6.17 offers none to a machine. A machine that uses the last branches is not kept there, and only one kind of it was tried.
