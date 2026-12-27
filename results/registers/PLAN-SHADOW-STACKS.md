# The registers of shadow stacks: what is fixed before the first round

Written on 26 December 2026, before a machine that holds a value in one of these registers went through any crash of ours. Its SHA-256 stands on the page of the results.

## The question

A machine on a real server can write `IA32_XSS`, `U_CET`, `S_CET`, `PL0_SSP` to `PL3_SSP` and the address of the table of shadow stacks for interrupts, also while it has shadow stacks switched off. KVM offers them where the processor has them, and virtax hides nothing. Our second Linux has a place for each of them, and none was ever tried: the virtual servers of all our tests run in QEMU 8.2.2, which does not know shadow stacks, so a machine in them has no such registers. [The plan of the other rounds](PLAN.md) says so too. If one of them came back wrong, nothing would say so.

## What is played

The same as in the other rounds: the same machine, the same programs of the release de53afe1b208, the same judge, `tests/rounds/cpu.sh`. One thing is changed: the test server runs in QEMU 11.0.3, as Ubuntu 26.10 has it, unpacked into a folder of its own. It passes the shadow stacks of the processor on. That the machine then holds all eight registers was seen before, without a crash. Shadow stacks for programs of the test server's own Linux are switched off (`nousershstk`), as in all our test servers.

| Series | Seeds | Kinds, in this order, once each | Rounds |
|---|---|---|---:|
| `shadow-stacks` | 501 to 508 | `CONTROL-odd`, `1-odd`, `1-odd-nmi`, `1-odd-at-entry`, `1-odd-at-left`, `1-odd-at-told`, `1-odd-at-back`, `1-odd-at-interrupt` | 8 |

A trial with the seed 500 comes before it. It is not counted, and if it finds a wrong register, that is told all the same.

## What counts as right

The same as in the plan of the other rounds, decided by `tests/rounds/cpu/count.py` from the raw files alone. Besides that:

- `CONTROL-odd` has to name each of the eight registers above among those that were changed. One that it does not name does not count as tried.
- The judge's line says which registers the machine did not have (`not_there`). In this series nothing may stand there. A round in which something does is told and does not count, as one that is INCOMPLETE.

One wrong register, whatever it is, and no further round is played until it is known why. A round that is INCOMPLETE or INVALID is shown with its reason and played again once at the end, with the next free seed from 509 on.

## What it cannot show

- A machine that has shadow stacks switched on (`CR4.CET`): our part refuses to keep it, and these rounds do not change that.
- A real server. These are virtual ones, one kind of processor, one build of the kernel.
