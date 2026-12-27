# The registers of shadow stacks once more: what is fixed before the next order

Written on 27 December 2026, after the third round of [the first plan](PLAN-SHADOW-STACKS.md) was WRONG and before anything was played after it. The first plan stays as it is. Its SHA-256 and that of this one stand on the page of the results.

## What happened

The series `shadow-stacks` had its control (seed 501, every register changed and named), one round `1-odd` (502, RIGHT with all 88 registers) and one round `1-odd-nmi` (503, WRONG). In the last one the machine went on, and `PL0_SSP`, `PL1_SSP`, `PL2_SSP`, `PL3_SSP` and the table of shadow stacks for interrupts (`ISST`) came back as 0. The 79 other registers that were compared in that turn were right. As the plan orders it, nothing more was played.

## What we believe, by reading alone

The program that plays the server changed them, and not the crash. For the interrupt that makes the server panic in this kind of round, QEMU reads the registers of each of the server's processors and writes them back. QEMU 11.0.3 asks a wrong word of CPUID before it reads exactly these five (`target/i386/kvm/kvm.c`, line 5024) and the right word before it writes them (line 4539). So it writes the 0 that it began with. QEMU has repaired that: in 11.0.4, and in the source of 11.1.4.

## Part A: the same order without a crash

A server with the machine of `odd/`, protected as before a round. QEMU gets 5 orders to say the server's registers and then 5 interrupts like the one of `1-odd-nmi`. The server's Linux is told before that it shall survive them, and nothing crashes. The machine itself names each register that is not what it had been: `DRY=1 LOOKS=5 tests/rounds/cpu.sh`, read by `cpu/looked.py`.

| Seed | QEMU | What has to come |
|---:|---|---|
| 520 | 11.0.3 of Ubuntu 26.10 (`1:11.0.3+ds-2ubuntu2.1`) | the five and `DR7`, and no other |
| 521 | 11.1.4 of Debian's testing (`1:11.1.4+ds-1`) | `DR7`, and no other |

`DR7` was not in what we believed. A dry run of this very test in QEMU 8.2.2, which has none of the registers in question, named it after each of its 4 orders (seed 900, not counted). By the source of KVM on the computer below, that is KVM's: while a machine inside of a server runs, KVM says the server's own `DR7` and takes it back as the machine's. In a crash our reader takes `DR7` from another place, and so far it was right in each round `1-odd-nmi`.

An order can fall between two turns of the machine, and then it changes nothing that is compared. So part A is as it has to be when, under QEMU 11.0.3, the five are named after at least 3 of the 5 orders of each kind, and under 11.1.4 after none, and when no register but these and `DR7` is named at all. If it is not so, what we believe is wrong or not all of it. Then part B is not played.

## Part B: the rounds again, under QEMU 11.1.4

The same machine, the same programs of the release de53afe1b208, the same judge, the same kinds. Only the QEMU is another one.

| Series | Seeds | Kinds, in this order | Rounds |
|---|---|---|---:|
| `shadow-stacks-2` | 531 to 538 | `CONTROL-odd`, `1-odd`, `1-odd-nmi`, `1-odd-at-entry`, `1-odd-at-left`, `1-odd-at-told`, `1-odd-at-back`, `1-odd-at-interrupt`, once each | 8 |
| `shadow-nmi` | 551 and 552 | `1-odd-nmi`, twice | 2 |

A trial with the seed 530 comes before them and is not counted. What counts as right is what the first plan says: the control names each of the eight registers, nothing stands under `not_there`, and one wrong register, whatever it is, ends everything until it is known why. A round that is INCOMPLETE or INVALID is shown with its reason and played again once, with the next free seed from 539 on, or from 553 on for the second series. Rounds for which no time is left are named on the page as not played.

## What stays, and what this cannot show

- The WRONG round stays on the page as WRONG, with the number of rounds of its series, and is in no sum of the rounds under 11.1.4.
- The files of that round do not say what the five were before our module read them. Part A can show that the same order alone does the same to them, and no more.
- A real server: there no program writes registers back, and none of these rounds ran on one.
- A machine that has shadow stacks switched on. Our part refuses to keep it.
