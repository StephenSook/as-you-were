# Every register of a machine, each with a value that nothing else has

When a server's Linux crashes, my part reads what the processors of its machines held, out of KVM's memory and out of the server's processors. Then the machine goes on in the second Linux. Does every register come back?

A machine with a Linux cannot say. Its Linux gives most registers one value and leaves it there, often the same that the server's Linux has. So these rounds have a machine without a Linux ([`odd.c`](../../tests/rounds/cpu/odd/odd.c)). It puts an odd value into each register that it may write, 80 of them, holds them while the server crashes, and compares each one afterwards.

**Under the QEMU of Ubuntu 24.04, no register came back wrong: 22 of 30 rounds are RIGHT. In the 8 others nothing was compared. Each of the eight was played once more, and those are RIGHT.** <!-- fact: counted-registers --> **With the release installed the usual way, one crash was judged, and it is RIGHT.** <!-- not a result: one round, the series installed below -->

**Under a newer QEMU, one round was WRONG: five registers of shadow stacks came back as 0.** The QEMU that played that server, 11.0.3, does the same to them when nothing crashes, so I take it for the cause. Under a QEMU that has this repaired, 9 of 11 of these rounds are RIGHT, and in the 2 others nothing was compared. <!-- fact: counted-registers-qemu-11.1.4 --> [What happened there](#the-round-that-was-wrong).

| Series | What was played | How it ended |
|---|---|---|
| [`trial`](trial.tar.xz) | one round before the first that counts | 1 RIGHT |
| [`places-stopped`](places-stopped.tar.xz) | the control, as the first round of `places`: its own list had one register too few, so the run ended there | 1 WRONG |
| [`trial-2`](trial-2.tar.xz) | one round before `places` was begun once more | 1 RIGHT |
| [`places`](places.tar.xz) | the crash at a named step of KVM on its way into the machine or out of it, inside it, and out of an interrupt: nine kinds, twice each. Two of the 18 are the control | 8 RIGHT, 2 WRONG, 8 INCOMPLETE |
| [`chance`](chance.tar.xz) | three of these kinds, twice each, wherever the crash falls | 6 RIGHT |
| [`trial-3`](trial-3.tar.xz) | one round after the test was repaired | 1 RIGHT |
| [`replays-one`](replays-one.tar.xz) | the first four of the eight rounds that said nothing, once more | 4 RIGHT |
| [`replays-two`](replays-two.tar.xz) | the other four | 4 RIGHT |
| [`installed-trial`](installed-trial.tar.xz) | one crash of a server with the release installed, before the one that counts | 1 INCOMPLETE |
| [`installed-trial-2`](installed-trial-2.tar.xz) | the same once more, after the test was repaired | 1 RIGHT |
| [`installed`](installed.tar.xz) | the one that counts, on another new server | 1 RIGHT |
| [`shadow-trial`](shadow-trial.tar.xz) | QEMU 11.0.3, whose processors have eight registers more: one round before the first that counts | 1 INCOMPLETE |
| [`shadow-stacks`](shadow-stacks.tar.xz) | QEMU 11.0.3: the control and seven kinds, once each. The third round was WRONG, and that ended it | 1 RIGHT, 2 WRONG, one of them the control. 5 not played |
| [`shadow-trial-2`](shadow-trial-2.tar.xz) | QEMU 11.1.4: one round before the first that counts | 1 RIGHT |
| [`shadow-stacks-2`](shadow-stacks-2.tar.xz) | QEMU 11.1.4: the same eight rounds with new seeds | 5 RIGHT, 1 WRONG, 2 INCOMPLETE, and the WRONG one is the control |
| [`shadow-replays-2`](shadow-replays-2.tar.xz) | QEMU 11.1.4: those that said nothing, once more | 2 RIGHT |
| [`shadow-nmi`](shadow-nmi.tar.xz) | QEMU 11.1.4: the kind that had been WRONG, twice more | 2 RIGHT |

**The control has to be WRONG.** In it the second Linux changes one bit in every register that it has read, before the machine goes on. The machine named each of the 80. A register that it had not named there would count as not tried. When it was played for the first time, the machine named one too few: `MISC_ENABLE`. The test had not changed it, because the control's list did not have it. [What was done then](PLAN-AGAIN.md) was written down before the next round, and a test holds the two lists against each other now. That note had one wrong sentence at first, so it has two sums. The first version, of 22:51 UTC on 26 December 2026, is void: `f2e985a73ae8392704ae2b40102d7dfadca3dac509e45de3cda6741debaa97dc`. The one of 23:45 UTC is in force: `7d396544f92c0b4d1780822b0edadb13b42f8e3599ff2d6741e99688229ca6c1`. The first one said that the machine had already named `MISC_ENABLE` in a trial without a crash, and in that trial it did not have this register. Both were written before the next round, and what is played, the seeds and what counts as right are the same in both.

**The first trial with the installed release said nothing.** The test did not bring back the program that listens for the machine, so its file is empty, and the round is INCOMPLETE. The test was repaired, the trial played again, and then the round that counts.

**Eight rounds of `places` said nothing.** In none of them was a register wrong. Four times the crash fell between two turns of the machine, when it holds nothing. Four times the machine never came to the place where it was waited for: Linux had left it on the very processor that waited. That was a weakness of the test and not of the release. It was repaired, and each of the eight was [played once more](plans.tar.xz), by the plan `PLAN-REPLAYS.md` in that pack. The eight stay in the table as they were.

| Kind | Where the crash falls | QEMU 8.2.2, 7.0.0-56-generic | QEMU 11.0.3, 7.0.0-56-generic | QEMU 11.1.4, 7.0.0-56-generic |
|---|---|---|---|---|
| `1-odd` | wherever the machine is | 4 of 5 | 1 of 1 | 1 of 1 |
| `1-odd-nmi` | the same, and the server's own processor that runs the machine is the one that panics | 4 of 4 | 0 of 1, 1 WRONG | 3 of 4 |
| `1-odd-at-entry` | the last step of KVM before the machine | 2 of 4 | not played | 1 of 1 |
| `1-odd-at-left` | the first step after it | 2 of 4 | not played | 1 of 1 |
| `1-odd-at-told` | KVM has said that the machine stopped, and still has what it had handed it | 2 of 3 | not played | 1 of 1 |
| `1-odd-at-back` | KVM has looked what the machine did not get | 2 of 4 | not played | 1 of 2 |
| `1-odd-at-interrupt` | in the interrupt that took the processor out of the machine | 4 of 4 | not played | 1 of 1 |
| `1-odd-calls` | wherever the machine is, while it calls its monitor all the time | 2 of 2 | not played | not played |
| Held, and named in no control | | none | none | none |
| RIGHT, but never with the last branches compared | | `1-odd-at-back`, `1-odd-at-left` | none | `1-odd`, `1-odd-at-entry`, `1-odd-at-left` |

A number counts the rounds that are RIGHT, of all that were played, the replays among them. A control in which the machine lets the processor note its last branches does not name those four registers, because they change by themselves then. Both controls of `places` were such ones. The one of `places-stopped` named them.

**A place without a right round was not tried.** Its cell says so, and no sentence of mine speaks of every place.

**Which programs.** The programs are those of the release `de53afe1b208`: its module, its monitor, and its reader of the state. In all series but the three `installed` ones a small program of the test starts the machine and brings it back, instead of virtax's worker and my `raise-next`. In those three all of it is the release, installed by its own installer, and `vx machine create` made the machine.

**Which QEMU.** 8.2.2 is the one of Ubuntu 24.04. 11.0.3 is the package of Ubuntu 26.10 (`1:11.0.3+ds-2ubuntu2.1`) and 11.1.4 the one of Debian's testing (`1:11.1.4+ds-1`). Both were unpacked into folders of their own and not installed. Only the newer two pass the registers of shadow stacks on to a server.

**The plans were there first.** [The plan of the rounds](plans.tar.xz), `PLAN.md` in the pack, has the SHA-256 `c43b38e40c5a081c079ec471493cf78d6a4e9960dc6893f7f077dd30cc7ef40c`, [what was fixed before the series was begun once more](PLAN-AGAIN.md) `7d396544f92c0b4d1780822b0edadb13b42f8e3599ff2d6741e99688229ca6c1`, [the one of the eight replays](plans.tar.xz), `PLAN-REPLAYS.md`, `da671f66b50f423c4d158c19771d8d048cdddd9621ac405895096dfef68e202c`, [the one of the installed release](plans.tar.xz), `PLAN-INSTALLED.md`, `2b2e2fe12168787d386f53a172418d684283ed083f30ded466ed9117b787aac1`, [the one of the registers of shadow stacks](PLAN-SHADOW-STACKS.md) `2ff3a791a49a1d7e7b549997c0b22cee729f9194a50d4d7f0cff899da3459c14`, and [what was fixed after its third round was WRONG](PLAN-SHADOW-STACKS-AGAIN.md) `e4908b4b95d46f6f0512f81e9b39014f27c565f409ab587a9a80d09fae7daf0f`. They fix the seeds, the kinds, the number of rounds and what counts as right. Three of them are packed, byte for byte as they were fixed, and [`plans.sha256`](plans.sha256) has the sums of these three.

**The tests as they were played.** The tests were repaired between the series. The plans name three commits for that, `c4fbc6947`, `ae8c32e9d` and `36b201882`. These, and the six with which the series were played, are lab commits, kept in my private repository. Instead [`tests.tar.xz`](tests.tar.xz) has the files of the tests as they were at each series, and [`tests.sha256`](tests.sha256) has the SHA-256 of each file and says which series was played with which. What the first two changed is there from `trial-2` on, and what the third changed from `trial-3` on. That each plan was committed before its first crash can be seen in the private repository alone. Here only the plans themselves say when they were written.

## The round that was WRONG

It is `1-odd-nmi-1` of `shadow-stacks`: the server's own processor that runs the machine gets an interrupt that cannot be shut out, and panics. The machine went on. `PL0_SSP`, `PL1_SSP`, `PL2_SSP`, `PL3_SSP` and `ISST`, the address of the table of shadow stacks for interrupts, had their odd values before the crash and were 0 after it. The 79 other registers that it compared in that turn were right. My part did not say that something was wrong. <!-- not a result: one round, the machine's own words in its console.txt -->

By its source, QEMU can do this without a crash. It sends the interrupt, and for that it reads the registers of the server's processors and writes them back. QEMU 11.0.3 asks a wrong word of CPUID before it reads just these five, so it does not read them, and writes back 0 (`target/i386/kvm/kvm.c`, lines 5024 and 4539). In 11.0.4 and in 11.1.4 that is repaired.

So the same interrupts were sent to a server that survives them, with no crash at all, and the machine was asked which registers had changed:

| Look | QEMU | What QEMU was told | What the machine named |
|---|---|---|---|
| [`looks-11.0.3`](looks-11.0.3.tar.xz), seed 520 | 11.0.3 | 5 orders to say the registers | PL0_SSP changed after 5, PL1_SSP changed after 5, PL2_SSP changed after 5, PL3_SSP changed after 5, ISST changed after 5, DR7 changed after 5 |
| [`looks-11.0.3`](looks-11.0.3.tar.xz), seed 520 | 11.0.3 | 5 interrupts from outside | PL0_SSP changed after 5, PL1_SSP changed after 5, PL2_SSP changed after 5, PL3_SSP changed after 5, ISST changed after 4, DR7 changed after 4 |
| [`looks-11.1.4`](looks-11.1.4.tar.xz), seed 521 | 11.1.4 | 5 orders to say the registers | DR7 changed after 4 |
| [`looks-11.1.4`](looks-11.1.4.tar.xz), seed 521 | 11.1.4 | 5 interrupts from outside | DR7 changed after 5 |

So QEMU 11.0.3 sets the five to 0 when nothing crashes, and 11.1.4 does not. [The plan](PLAN-SHADOW-STACKS-AGAIN.md) had said before what has to come out, `DR7` with it. So I take QEMU for the cause of the WRONG round. One thing is not shown: the files of that round do not say what the five were before my module read them. An order that falls between two turns of the machine changes nothing that it compares, so a number can be 4.

`DR7` was expected in both, and it is something else: while a machine inside a server runs, KVM on the computer below takes the server's own `DR7` for the machine's when QEMU reads and writes it. After a panic by such an interrupt my reader took `DR7` from KVM's own copy, which QEMU does not touch, and it was right in each of those rounds. <!-- not a result: the rounds of the kind 1-odd-nmi above -->

On a real server no program writes registers back like that, but no such server was tried with these eight registers.

## Which registers

The machine asks the processor what it has, and holds 80 registers: <!-- not a result: what the machine says of itself -->

| Kind | Registers |
|---|---|
| General | `rax`, `rbx`, `rdx`, `rsi`, `rdi`, `rbp`, `r8` to `r15`, `rsp`, the flags |
| Control | `CR0`, `CR2`, `CR3`, `CR4`, `CR8`, `XCR0`, `EFER` |
| Breakpoints | `DR0` to `DR3` all at once, `DR6` with its unusual bits, `DR7` |
| Segments and tables | `ds`, `es`, `fs`, `gs`, `ldtr` with its table, `tr`, the sizes of both descriptor tables |
| Numbers and vectors | the x87 unit with its stack, `MXCSR`, `xmm`, `ymm`, the masks, both parts of `zmm` |
| Rights of keys | `PKRU` |
| System calls | `STAR`, `LSTAR`, `CSTAR`, `SFMASK`, the three `SYSENTER` registers |
| Bases and names | `FS_BASE`, `GS_BASE`, `KERNEL_GS_BASE`, `TSC_AUX` |
| Protection against guessing | `SPEC_CTRL` and its virtual form |
| Counters | two pairs of performance counters |
| Debugging | `DEBUGCTL` and the four last-branch registers |
| Rest | `PAT`, `HWCR`, the ratio and the offset of the time counter, `MISC_ENABLE`, `MISC_FEATURES`, `POLL_CONTROL`, four of the local interrupt controller |

It is not in the list: `rcx`, `rip` and `cs`, without which it could not compare, and what a system does with a register. If `rip` were wrong, the machine would not go on at the place where it stood, and it says at which turn that was. The two `SYSENTER` addresses have 32 bits here, because KVM keeps no more of them for a machine on AMD (`svm.c`, `svm_set_msr`).

Under QEMU 11 it holds eight more: `IA32_XSS`, `U_CET`, `S_CET`, `PL0_SSP` to `PL3_SSP` and the address of the table of shadow stacks for interrupts.

Before these rounds many of them were only read out of KVM's source and never tried with an unusual value in a crash: `TSC_AUX`, `SPEC_CTRL` and its virtual form, `CSTAR`, the `SYSENTER` registers, `CR2`, `CR8`, `PAT`, more than one breakpoint at a time, the unusual bits of `DR6`, and the last-branch registers.

## What these rounds cannot show

- The servers are virtual ones on one computer with an AMD EPYC 4345P, with Ubuntu's kernel 7.0.0-56-generic.
- The machine has one processor and runs only as a kernel does, never in a program of less right. [The rounds with a Linux in the machine](../processors/README.md) have that.
- A machine that has shadow stacks switched on (`CR4.CET`) is not brought back. After the crash, in the second Linux, my reader refuses it with the words `it uses shadow stacks, and virtax's state has no place for their pointer`. That machine stays down until a person stops it, and then it starts from its disk. If no machine of the server goes on, the server restarts, and its machines start from their disks. It does not restart for a single machine that stays down after its third crash in ten minutes. I found nothing in my source that says so before a crash. All this is read, and the refusal has a unit test (`raise/state/src/state.rs`): no such machine was crashed.

## Count again

`python3 -I tests/rounds/cpu/count.py <folder of a round>` judges a round from its raw files. `tests/rounds/test_registers.py` unpacks all of them, does that, and holds this page and the plans against what comes out. [`count.txt`](count.txt) is what it says of each round.
