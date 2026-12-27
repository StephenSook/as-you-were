# Which kernel a server may have

Our part has no kernel of its own. The server keeps the one that Ubuntu gave it, and our code is in virtax's own kernel module, which DKMS builds for each kernel that the server gets. The second Linux is the same file, `/boot/vmlinuz-$(uname -r)`.

But after a crash we read what the dead kernel's KVM knew of each machine, and that is only done for builds that somebody has read and crashed. Every other build is refused by its name and by the ids of its three parts, before anything is kept. This page says which builds were tried, and what was found.

[The plan](PLAN.md) was written before the first judged crash on another build. Its SHA-256 is `76badb586a952bdda6fbcd221e8e47f2477004742b9282fc455ef1f2799478ef`.

| Kernel of Ubuntu 24.04 | virtax's module with our part | The places in KVM are found by name | Crashes judged | Machines are kept |
|---|---|---|---|---|
| `7.0.0-56-generic` | builds and loads | yes | all the others of this repository | yes |
| `7.0.0-44-generic` | builds and loads | yes, all 266 places and numbers | 3 of 3 with everything installed, and 10 of 10 with a second program: the machine went on <!-- fact: kernels-went-on-qemu-6db2bdf1-3ab04ec2, counted-kernel-44 --> | yes, since this page |
| `6.17.0-42-generic` | builds and loads, and virtax itself runs a machine | yes, with a repair, see below | none | **no**, for what is said below |
| 6.8 | not tried: virtax's own module asks for 6.17 or a later one (`dkms/dkms.conf`), and its installer refuses an older one | | none | no |

`7.0.0-44` and `6.17.0-42` are the two builds on which virtax tests its own module (`virtax/worker/kernel/try/in-stock-vm`).

These are also the builds that Ubuntu 24.04 gives today. By its package lists of 25 December 2026 a server that takes all updates gets `7.0.0-56` from `linux-generic-hwe-24.04`, and one that takes only the security updates gets `7.0.0-44` from the same package. `linux-image-generic-6.17` is `6.17.0-42`. <!-- not a result: what apt-cache policy says of noble-updates and noble-security -->

## Why a build is refused until somebody has read it

Where a value lies is asked from the kernel that runs, by its own type information. Our code asks for 266 places and numbers. On `7.0.0-44` two of them are others than on `7.0.0-56`, on `6.17.0-42` 110 are, and no name is gone. What each build says is kept here: [7.0.0-56](places-7.0.0-56.txt), [7.0.0-44](places-7.0.0-44.txt), [6.17.0-42](places-6.17.0-42.txt). The files were made from the type information in Ubuntu's packages and not from a running kernel, so their first lines are empty. When a name is gone, that build is refused by itself. What cannot be asked is the moment: from which instruction to which one a value in the processor is the machine's, and from where on it is the server's again.

So each value that our code takes from a processor, or whose meaning has no type information, was read in Ubuntu's own source of the three builds. There are 14 such points. **Two of them would be really wrong on 6.17.0-42, and the build id held both back.**

The first is PKRU, the rights of protection keys. On 7.0 the machine's PKRU is in the processor from before the entry until KVM has looked why the machine stopped. On 6.17 the server's own is back right after the last instruction of the machine, in the same function. Our reader would take the server's value for the machine's. Most machines have the same value as the server's programs, so it would hardly be noticed. A program that uses protection keys would go on with rights that it had not given.

The second is five registers: DEBUGCTL and the four in which the processor notes its last branches. The KVM of 7.0 lists them as part of a machine's state and takes them back. The KVM of 6.17 does not list them, and for the last four it has no way to take them back. Our reader gives a machine what KVM lists. So a machine with a value in one of them would go on with 0 there, and nothing would say so. That is a limit of that KVM and not of virtax, whose own save asks KVM for the same list.

Reading had found the first of the two and had missed the second. That one was found on 27 December 2026, before any crash on 6.17, when the list of a running 6.17.0-42 was held against that of 7.0: it has 91 registers there, and 96 on both builds of 7.0. <!-- not a result: what KVM_GET_MSR_INDEX_LIST gave in one test server of each kind -->

| Value | 7.0.0-56 | 7.0.0-44 | 6.17.0-42 | Where our code takes it |
|---|---|---|---|---|
| PKRU | the machine's in `x86.c` 11031 to 11061 | 11012 to 11042 | **`svm.c` 4284 to 4327 only: the server's at our note (4367) and at an interrupt after 4328** | the processor, at our note or at the interrupt |
| XCR0, IA32_XSS | `x86.c` 10995 to 11095 | 10976 to 11076 | `svm.c` 4284 to 4327 | KVM's memory, the same on all three |
| Vector and floating point registers | from `x86.c` 10988 until the thread gives them up | 10969 | 10977 | saved by us in the processor, or KVM's own copy |
| DR0 to DR3 | loaded at 10997 to 11009, read back at 11071 | 10978, 11052 | 10984, 11046 | the processor or KVM's fields |
| DR6, DR7 | KVM's fields, and the control block while the machine has them for itself | the same | the same | as KVM does |
| CR2, RAX, RSP, RIP | in KVM's memory from `svm.c` 4495, before interrupts are let in at 4510 | 4471, 4486 | 4312, 4328 | KVM's memory |
| STAR, LSTAR, CSTAR, SFMASK, KERNEL_GS_BASE, SYSENTER, FS, GS, TR, LDTR | saved by VMSAVE while interrupts are shut out | the same | the same | the control block |
| SPEC_CTRL | saved while interrupts are shut out | the same | the same place, the lower 32 bits | KVM's memory or the control block |
| TSC_AUX | each write of the machine is seen by KVM | the same | the same | KVM's memory |
| Performance counters | the switch `enable_mediated_pmu` has to be off | the same | there is no such switch: our reader takes that for a fault and stops | KVM's memory |
| Shadow stacks | a machine that has them switched on is refused | the same | KVM has none for AMD | KVM's memory |
| DEBUGCTL and the last branches | the control block, and KVM lists them and takes them back | the same | the control block too, but **KVM does not list them, and takes the last branches back in no way** | the control block |

The line numbers are those of Ubuntu's source packages of each build. All of this table is read. What was run is in the table above and [in the rounds with an odd value in every register](../registers/README.md).

## 6.17.0-42-generic, in a test server and without a crash

- virtax's module with our part in it is built and loads, and virtax starts a machine.
- The release `de53afe1b208` says no before it installs anything: `FAIL  kernel        6.17.0-42-generic (wanted: 7.0.0-*-generic of Ubuntu)`.
- Its reader says no as well, by the build: `the state of a machine was never read on Linux 6.17.0-42-generic`.
- Behind that the released reader of the names stops too, with a reason that is wrong: it read a type of the kernel out of the module's file. It could only refuse because of that, and never take a wrong place. It is repaired since `d0b874fcf`, and what is read on 7.0.0-56 is the same byte for byte.

A reader that takes PKRU from KVM's own memory, where 6.17 has it, is written and tested without a crash. It is not in any build until a crash on 6.17 was judged.

## 7.0.0-44-generic

The plan asked for 14 crashes on this build: 11 rounds with a small program of our tests, and 3 with everything installed. All 14 came out as they had to. Fourteen crashes are no rate. They show that nothing was wrong each time. <!-- not a result: what the plan asked for, and the two parts of it are below -->

### With everything installed

| Crash | Seed | Both judges | Went on | Silent for |
|---|---:|---|---|---:|
| [`installed-44-1`](installed-44-1/judged/) | 647850093 | PASS | yes | 1,666 ms <!-- fact: kernels-silence-installed-44-1 --> |
| [`installed-44-2`](installed-44-2/judged/) | 957173726 | PASS | yes | 1,656 ms <!-- fact: kernels-silence-installed-44-2 --> |
| [`installed-44-3`](installed-44-3/judged/) | 1758088122 | PASS | yes | 1,769 ms <!-- fact: kernels-silence-installed-44-3 --> |

A trial came before them, as the plan says: also PASS, silent for 3,347 ms, and in no number. <!-- not a result: the trial, its files are in trial-installed.tar.xz --> It was the first crash of its server, and [such a crash took longer elsewhere too](../first-crash/README.md). An earlier try of the trial never came to its crash: it was started without a network of its own, which `run.py` asks for. [`orders.jsonl`](orders.jsonl) has the orders of the three that count, and the trial's order is in its pack.

What was installed is the finished build `6db2bdf1b09a`, by its own installer, with two files of a later tree in it. One is `raise-state`, the program that reads the state of the machines and holds the table of kernels: it had the row of this build. The other is `preflight.sh`, the installer's check. All other programs were those of `6db2bdf1b09a` byte for byte. Each round's `meta.json` has the SHA-256 of every program, and that of `raise-state` begins with `0ae820b507b9`. <!-- not a result: names of builds and a checksum -->

**Why this speaks for the tree of this page.** The two parts that touch KVM are the ones that ran there:

- The kernel module: at the commit that added this page, `git diff --stat 6db2bdf1b09a HEAD -- virtax/worker/kernel` prints nothing.
- The reader: `raise-state`, built again from that commit, has the SHA-256 of the one that was crashed, `0ae820b507b90c2457d7692db81963a0bab5eb45e77b8c780810f0f3bde0679f`. In `raise/`, `cargo build --release --locked -p raise-state --bins` makes it, in `target/x86_64-unknown-linux-musl/release/`. We compared it on the computer that had built the first one. <!-- not a result: a checksum -->

**What it does not speak for.** The other programs have changed since that build: the one that brings the machines back, the one that keeps the network, the first program of the second Linux, and virtax's worker and monitor. So has `preflight.sh`. They were not crashed on `7.0.0-44-generic`. That takes one more round, with the release that is made of this tree. [Its plan](PLAN-JOINED.md) was written before that release was built, and its SHA-256 is `a77755b2d373fa97b785b9687ea3892e1351bff22e83970b96f2d4620788940c`. Until it was played we do not say that the release protects machines on two builds of the kernel.

The tests were those of `3ab04ec26798`, a commit that is kept in our private repository and is not in this one. `meta.json` has the sum of each script that they used. `run.py` made the machine with `vx`, talked to it, and crashed the server's Linux. In each of the three runs it also played a round without a crash, and one in which the machine is started again. The judges have to say PASS to the first and FAIL to the second, and they did. [`again.txt`](again.txt) is what both judges say of these crashes from the raw files: `python3 tests/rounds/again.py results/kernels`.

### With a second program of ours

Before that this build was crashed 12 times with a small program of our tests, which starts a machine and brings it back: a trial and the 11 rounds of the plan. <!-- not a result: how many were played, how each ended is below -->

| Series | What was played | How it ended |
|---|---|---|
| [`trial-44`](trial-44.tar.xz) | one round before the first that counts | 1 RIGHT |
| [`places-44`](places-44.tar.xz) | eleven kinds once each: a machine with an odd value in every register at a named step of KVM and wherever it is, two with a Linux at work, and the control | 10 RIGHT, 1 WRONG, and that one is the control |

| Kind | Where the crash falls | QEMU 8.2.2, 7.0.0-44-generic |
|---|---|---|
| `1-odd` | wherever the machine is | 1 of 1 |
| `1-odd-nmi` | the same, and the server's own processor that runs the machine is the one that panics | 1 of 1 |
| `1-odd-at-entry` | the last step of KVM before the machine | 1 of 1 |
| `1-odd-at-left` | the first step after it | 1 of 1 |
| `1-odd-at-told` | KVM has said that the machine stopped, and still has what it had handed it | 1 of 1 |
| `1-odd-at-back` | KVM has looked what the machine did not get | 1 of 1 |
| `1-odd-at-interrupt` | in the interrupt that took the processor out of the machine | 1 of 1 |
| `1-odd-calls` | wherever the machine is, while it calls its monitor all the time | 1 of 1 |
| `1-busy-nmi` | a Linux with one busy processor, and its processor of the server panics | 1 of 1 |
| `2-busy` | a Linux with two busy processors | 1 of 1 |
| Held, and named in no control | | none |
| RIGHT, but never with the last branches compared | | `1-odd-at-back`, `1-odd-at-left`, `1-odd-calls`, `1-odd-nmi` |

A number counts the rounds that are RIGHT, of all that were played. [The page of the registers](../registers/README.md) says what the odd machine holds and what the control is.

**Which programs.** In these rounds the module and the monitor are those of our build `6db2bdf1b09a`. Our own three, `raise`, `raise-first` and `raise-state`, were built from the later tree that has the row of this kernel. A small program of the test starts the machine and brings it back, in place of virtax's worker and our `raise-next`. The tests were those of `715996087c4f`, which is not in this repository either. Their files are packed [beside the other page](../registers/tests.tar.xz), with [the SHA-256 of each](../registers/tests.sha256).

**These servers lacked a word on their kernel line.** Our test servers are started with `nousershstk`, because an older QEMU can hand a server the shadow stacks of the processor by half, and then its programs die. The servers with 7.0.0-44 had lost that word: an older kernel is started from a menu inside of GRUB's menu, and the variable with our words was not seen there. It changed nothing here. Under QEMU 8.2.2 these servers have no shadow stacks in their processors, and none of the rounds has such a fault. For the crashes with everything installed the test server was repaired, and they had the word.

### What an owner sees

- The release `de53afe1b208` refuses this build, with the right reason and one restart too late: its first check takes every `7.0.0-*-generic`, and `raise status` says no after the restart.
- Since `17d1ba615` the check before the installation asks our programs for their list. A build without the row says: `FAIL  kernel        the state of a machine was never read on Linux 7.0.0-44-generic (machines are kept on: 7.0.0-56-generic)`.
- A build with the row says: `ok    kernel        7.0.0-44-generic (machines are kept on: 7.0.0-56-generic, 7.0.0-44-generic)`.

## What these rounds cannot show

- All servers were virtual ones on one computer with an AMD EPYC 4345P. No real server ran another build than `7.0.0-56-generic`.
- A kernel of another distribution, or of Ubuntu 26.04, was not tried. virtax itself takes any kernel from 6.17 on, and its installer names those of Amazon Linux 2023, of Fedora 43 and of Debian 13's backports (`installer/node/install-node.sh`). Our check refuses all of them: it wants `7.0.0-*-generic` of Ubuntu.

## Ask the judges again

`python3 tests/rounds/again.py results/kernels --check` asks both judges about the three crashes and compares what they say with [`again.txt`](again.txt).

`python3 -I tests/rounds/cpu/count.py <folder of a round>` judges a round of the second program from its raw files. `tests/rounds/test_registers.py` unpacks all of them, does that, and holds this page and the plan against what comes out.
