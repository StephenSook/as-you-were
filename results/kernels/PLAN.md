# Other builds of the server's kernel: what is fixed before the first judged crash

Written on 26 December 2026, before a crash on any other kernel than 7.0.0-56-generic was judged. Its SHA-256 stands in the first line of the page of the results.

## The question

Our part has no kernel of its own. The server keeps the one that Ubuntu gave it, and our code is in virtax's kernel module. After a crash it reads what KVM knew of each machine out of the dead kernel's memory. Where each value lies, it asks that very kernel before the crash. What each value means, and at which moment it is the machine's, was read in the source of one build: 7.0.0-56-generic. So every other build is refused, by its name and by the ids of its three parts.

Which other builds can be let in, and what has to be shown first?

## Which kernels, and why these

1. **7.0.0-44-generic**, the build of Ubuntu 24.04 that virtax tests its own module on, of the same line as the one that we know.
2. **6.17.0-42-generic**, the line before it. virtax tests its module on this one too.
3. 6.8, with which Ubuntu 24.04 came out, falls away: virtax's own module asks for 6.17 or a later one, and its installer refuses an older one.

They come from Ubuntu's own archive, and are installed only inside of a test server.

## What a build has to show

1. virtax's module with our part in it compiles and loads there, by the release's own package.
2. The kernel names every place that we read, and the reader takes it.
3. **Without a row in the table the server says no**, with the build as the reason.
4. Its source was read beside the one of 7.0.0-56 at each point where our code takes a value from the processor and not from KVM's memory. Each difference is written down.
5. Then a trial build that has a row for it brings machines back in all of the crashes below, and every one is judged right.

Only then its row goes into the table, with the number of crashes on it on the page. A build that is refused stays refused, and the reason goes on the page. That is a result too.

## The crashes on 7.0.0-44-generic

Our programs, the module and the tests are those of the joined tree, with one change: the row of this build in the table of `raise/state/src/kernels.rs`, and its name in `raise/install/preflight.sh`. virtax's own programs are those of the joined release 6db2bdf1b09a. The server is a virtual one on a computer with an AMD EPYC 4345P.

| Series | Seeds | What | Rounds |
|---|---|---|---:|
| `places-44` | 401 to 411 | `tests/rounds/cpu.sh`: `CONTROL-odd`, `1-odd`, `1-odd-nmi`, `1-odd-at-entry`, `1-odd-at-left`, `1-odd-at-told`, `1-odd-at-back`, `1-odd-at-interrupt`, `1-odd-calls`, `1-busy-nmi`, `2-busy`, once each | 11 |
| `installed-44` | drawn by the test | `tests/rounds/run.py --suite A --takeover`: the release installed by its own installer, the crash taken by the installed second Linux, one new start of the server for each | 3 |

- The first series asks for each register alone. Its machine has no Linux and holds an odd value in every one ([the plan of those rounds](../registers/PLAN.md) says how, and what counts as right). `CONTROL-odd` has to be WRONG, and to name every register that the machine holds.
- The last two of that series have a Linux in the machine, one processor and two, that works all the time.
- The second series is the one of the release itself: `judge.py` decides from the raw files, and `recheck.go`, written apart from it, has to say the same.

A trial before each series shows only that the test works. The first has the seed 400. Neither is counted, and if one finds something wrong, that is told all the same.

## What counts as right

All 11 rounds of the first series as they have to be, and all 3 of the second PASS from both judges. One wrong round, whatever it is, and the build stays refused: no further round is played until it is known why. A round that is INCOMPLETE or INVALID is shown with its reason and played again once at the end, with the next free seed from 412 on, or the next number.

## 6.17.0-42-generic

Points 1 to 4 are done for it. By reading, one value is at another place there: the rights of protection keys, PKRU. On 7.0 the machine's PKRU is in the processor from before the entry until KVM has looked why the machine stopped, and on 6.17 only between the two instructions that let the processor's interrupts in and shut them out. Our reader would take the server's own value for the machine's, and nothing would say so. So no crash is played on it before that is repaired, and this plan orders none. If there is time for one, a new list with a sum of its own is written first.

## What these rounds cannot show

- 14 crashes are no rate. They show that nothing is wrong each time.
- One kind of processor, and a server that is itself a virtual one.
- A later build of Ubuntu than those of the table is refused until somebody has done the same for it.
