# Which kernel a server may have

My part has no kernel of its own. The server keeps the one that Ubuntu gave it, and my code is in virtax's own kernel module, which DKMS builds for each kernel that the server gets. The second Linux is the same file, `/boot/vmlinuz-$(uname -r)`.

But after a crash I read what the dead kernel's KVM knew of each machine, and that is only done for builds that somebody has read and crashed. Every other build is refused by its name and by the ids of its three parts, before anything is kept. This page says which builds were tried, and what was found.

[The plan](PLAN.md) was written before the first judged crash on another build. Its SHA-256 is `76badb586a952bdda6fbcd221e8e47f2477004742b9282fc455ef1f2799478ef`.

| Kernel of Ubuntu 24.04 | virtax's module with my part | The places in KVM are found by name | Crashes judged | Machines are kept |
|---|---|---|---|---|
| `7.0.0-56-generic` | builds and loads | yes | all the others of this repository | yes |
| `7.0.0-44-generic` | builds and loads | yes, all 266 places and numbers | 3 of 3 with everything installed, and 10 of 10 with a second program: the machine went on <!-- fact: kernels-went-on-qemu-6db2bdf1-3ab04ec2, counted-kernel-44 --> | yes, since this page |
| `6.17.0-42-generic` | builds and loads | yes, all 266 places and numbers | 10 of 10 with a second program that has my repaired reader: the machine went on. 3 of 3 with everything installed and the same reader. Another 3 of 3 before that had [the old reader](#with-everything-installed-the-old-reader-brought-the-machine-back) in the program that brings the machine back <!-- fact: kernels-went-on-qemu-6db2bdf1-ba6bb051, kernels-went-on-qemu-6db2bdf1-e3ee651f, counted-kernel-617 --> | yes, with three repairs, but for one that uses the last branches |
| 6.8 | not tried: virtax's own module asks for 6.17 or a later one (`dkms/dkms.conf`), and its installer refuses an older one | | none | no |

`7.0.0-44` and `6.17.0-42` are the two builds on which virtax tests its own module (`virtax/worker/kernel/try/in-stock-vm`).

These are also the builds that Ubuntu 24.04 gives today. By its package lists of 25 December 2026 a server that takes all updates gets `7.0.0-56` from `linux-generic-hwe-24.04`, and one that takes only the security updates gets `7.0.0-44` from the same package. `linux-image-generic-6.17` is `6.17.0-42`. <!-- not a result: what apt-cache policy says of noble-updates and noble-security -->

## Why a build is refused until somebody has read it

Where a value lies is asked from the kernel that runs, by its own type information. My code asks for 266 places and numbers. On `7.0.0-44` two of them are others than on `7.0.0-56`, on `6.17.0-42` 110 are, and no name is gone. What each build says is kept here: [7.0.0-56](places-7.0.0-56.txt), [7.0.0-44](places-7.0.0-44.txt), [6.17.0-42](places-6.17.0-42.txt). The files were made from the type information in Ubuntu's packages and not from a running kernel, so their first lines are empty. When a name is gone, that build is refused by itself. What cannot be asked is the moment: from which instruction to which one a value in the processor is the machine's, and from where on it is the server's again.

So each value that my code takes from a processor, or whose meaning has no type information, was read in Ubuntu's own source of the three builds. There are 14 such points. **Two of them would have been really wrong on 6.17.0-42, and the build id held both back until they were repaired.**

The first is PKRU, the rights of protection keys. On 7.0 the machine's PKRU is in the processor from before the entry until KVM has looked why the machine stopped. On 6.17 the server's own is back right after the last instruction of the machine, in the same function. My reader would have taken the server's value for the machine's. Most machines have the same value as the server's programs, so it would hardly have been noticed. A program that uses protection keys would have gone on with rights that it had not given.

The second is five registers: DEBUGCTL and the four in which the processor notes its last branches. The KVM of 7.0 lists them as part of a machine's state and takes them back. The KVM of 6.17 does not list them, and for the last four it has no way to take them back. My reader gives a machine what KVM lists. So a machine with a value in one of them would have gone on with 0 there, and nothing would have said so. Such a machine is refused now. That is a limit of that KVM and not of virtax, whose own save asks KVM for the same list.

Reading had found the first of the two and had missed the second. That one was found on 27 December 2026, before any crash on 6.17, when the list of a running 6.17.0-42 was held against that of 7.0: it has 91 registers there, and 96 on both builds of 7.0. <!-- not a result: what KVM_GET_MSR_INDEX_LIST gave in one test server of each kind -->

| Value | 7.0.0-56 | 7.0.0-44 | 6.17.0-42 | Where my code takes it |
|---|---|---|---|---|
| PKRU | the machine's in `x86.c` 11031 to 11061 | 11012 to 11042 | **`svm.c` 4284 to 4327 only: the server's at my note (4367) and at an interrupt after 4328** | the processor, at my note or at the interrupt; on 6.17 KVM's field |
| XCR0, IA32_XSS | `x86.c` 10995 to 11095 | 10976 to 11076 | `svm.c` 4284 to 4327 | KVM's memory, the same on all three |
| Vector and floating point registers | from `x86.c` 10988 until the thread gives them up | 10969 | 10977 | saved by me in the processor, or KVM's own copy |
| DR0 to DR3 | loaded at 10997 to 11009, read back at 11071 | 10978, 11052 | 10984, 11046 | the processor or KVM's fields |
| DR6, DR7 | KVM's fields, and the control block while the machine has them for itself | the same | the same | as KVM does |
| CR2, RAX, RSP, RIP | in KVM's memory from `svm.c` 4495, before interrupts are let in at 4510 | 4471, 4486 | 4312, 4328 | KVM's memory |
| STAR, LSTAR, CSTAR, SFMASK, KERNEL_GS_BASE, SYSENTER, FS, GS, TR, LDTR | saved by VMSAVE while interrupts are shut out | the same | the same | the control block |
| SPEC_CTRL | saved while interrupts are shut out | the same | the same place, the lower 32 bits | KVM's memory or the control block |
| TSC_AUX | each write of the machine is seen by KVM | the same | the same | KVM's memory |
| Performance counters | the switch `enable_mediated_pmu` has to be off | the same | there is no such switch, and none is asked for | KVM's memory |
| Shadow stacks | a machine that has them switched on is refused | the same | KVM has none for AMD | KVM's memory |
| DEBUGCTL and the last branches | the control block, and KVM lists them and takes them back | the same | the control block too, but **KVM does not list them, and takes the last branches back in no way** | the control block |

The line numbers are those of Ubuntu's source packages of each build. All of this table is read. What was run is in the table above and [in the rounds with an odd value in every register](../registers/README.md).

## 7.0.0-44-generic

The plan asked for 14 crashes on this build: 11 rounds with a small program of my tests, and 3 with everything installed. All 14 came out as they had to. Fourteen crashes are no rate. They show that nothing was wrong each time. <!-- not a result: what the plan asked for, and the two parts of it are below -->

### With everything installed

| Crash | Seed | Both judges | Went on | Silent for |
|---|---:|---|---|---:|
| [`installed-44-1`](installed-44-1/judged/) | 647850093 | PASS | yes | 1,666 ms <!-- fact: kernels-silence-installed-44-1 --> |
| [`installed-44-2`](installed-44-2/judged/) | 957173726 | PASS | yes | 1,656 ms <!-- fact: kernels-silence-installed-44-2 --> |
| [`installed-44-3`](installed-44-3/judged/) | 1758088122 | PASS | yes | 1,769 ms <!-- fact: kernels-silence-installed-44-3 --> |

A trial came before them, as the plan says: also PASS, silent for 3,347 ms, and in no number. <!-- not a result: the trial, its files are in trial-installed.tar.xz --> It was the first crash of its server, and [such a crash took longer elsewhere too](../first-crash/README.md). An earlier try of the trial never came to its crash: it was started without a network of its own, which `run.py` asks for. [`orders.jsonl`](orders.jsonl) has the orders of the three that count, and the trial's order is in its pack.

What was installed is the finished build `6db2bdf1b09a`, by its own installer, with two files of a later commit in it:

| File | From | SHA-256 |
|---|---|---|
| `raise-state`: holds the table of kernels, and tells virtax's module where everything is | `3ab04ec26798` | `0ae820b507b90c2457d7692db81963a0bab5eb45e77b8c780810f0f3bde0679f` |
| `raise/install/preflight.sh`: the installer's check | `3ab04ec26798` | `6b500858018b643e2e31f605edd58cd490387ef4bbd6bdd9e7f01faeca9a4222` |
| `raise-next`: brings the machines back, with the same reader inside | the build `6db2bdf1b09a` | `2effa47e10679eea5b606e9a298578329343c2e435dbd8c2436b5e66928e7969` |
| all other programs, virtax's too | the build `6db2bdf1b09a` | in each round's `meta.json` |

**Why this speaks for the tree of this page.** The two parts that touch KVM are the ones that ran there:

- The kernel module: at the commit that added this page, `git diff --stat 6db2bdf1b09a HEAD -- virtax/worker/kernel` prints nothing.
- The reader: `raise-state`, built again from that commit, has the SHA-256 of the one that was crashed, `0ae820b507b90c2457d7692db81963a0bab5eb45e77b8c780810f0f3bde0679f`. The one inside `raise-next` was that of `6db2bdf1b09a`. What it does with a record (`raise/state/src`: `record.rs`, `state.rs`, `msrs.rs`, `names.rs`, `xsave.rs`) is the same code there and in that commit, but for one more test. In `raise/`, `cargo build --release --locked -p raise-state --bins` makes it, in `target/x86_64-unknown-linux-musl/release/`. I compared it on the computer that had built the first one. <!-- not a result: a checksum -->

**The reader has changed since, for 6.17.0-42.** So the one of this tree is not the very one that was crashed on this build. On both builds of 7.0 it says the same as before, byte for byte, in all that I compared ([what my reader had to learn](#what-my-reader-had-to-learn)). It is in the release that was crashed on this build later, [see below](#the-release-0c6fcfa0f832-on-both-kernels).

**What it does not speak for.** The other programs had changed since that build: the one that brings the machines back, the one that keeps the network, the first program of the second Linux, and virtax's worker and monitor. So has `preflight.sh`. They were not in these crashes. That took a crash with a usual Linux and one with the machine that holds odd registers, with the release that was made next. [Their plan](PLAN-JOINED.md) was written before that release was built, and its SHA-256 is `bdab64aeb66171cccc9f37f2eab1bfee2dd6588fe9a64285b0320a69908ffe63`. [Both came out as it wants](#the-release-0c6fcfa0f832-on-both-kernels).

The tests were those of `3ab04ec26798`, a lab commit, kept in my private repository. `meta.json` has the sum of each script that they used. `run.py` made the machine with `vx`, talked to it, and crashed the server's Linux. In each of the three runs it also played a round without a crash, and one in which the machine is started again. The judges have to say PASS to the first and FAIL to the second, and they did. [`again.txt`](again.txt) is what both judges say of these crashes from the raw files: `python3 tests/rounds/again.py results/kernels`.

### With a second program of mine

Before that this build was crashed 12 times with a small program of my tests, which starts a machine and brings it back: a trial and the 11 rounds of the plan. <!-- not a result: how many were played, how each ended is below -->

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

**Which programs.** In these rounds the module and the monitor are those of my build `6db2bdf1b09a`. My own three, `raise`, `raise-first` and `raise-state`, were built from the later tree that has the row of this kernel. A small program of the test starts the machine and brings it back, in place of virtax's worker and my `raise-next`. The tests were those of `715996087c4f`, which is not in this repository either. Their files are packed [beside the other page](../registers/tests.tar.xz), with [the SHA-256 of each](../registers/tests.sha256).

**These servers lacked a word on their kernel line.** My test servers are started with `nousershstk`, because an older QEMU can hand a server the shadow stacks of the processor by half, and then its programs die. The servers with 7.0.0-44 had lost that word: an older kernel is started from a menu inside of GRUB's menu, and the variable with my words was not seen there. It changed nothing here. Under QEMU 8.2.2 these servers have no shadow stacks in their processors, and none of the rounds has such a fault. For the crashes with everything installed the test server was repaired, and they had the word.

### What an owner sees

- The release `de53afe1b208` refuses this build, with the right reason and one restart too late: its first check takes every `7.0.0-*-generic`, and `raise status` says no after the restart.
- Since `17d1ba615` the check before the installation asks my programs for their list. A build without the row says: `FAIL  kernel        the state of a machine was never read on Linux 7.0.0-44-generic (machines are kept on: 7.0.0-56-generic)`.
- A build with the row says: `ok    kernel        7.0.0-44-generic (machines are kept on: 7.0.0-56-generic, 7.0.0-44-generic)`.

## 6.17.0-42-generic

[The plan](PLAN-6.17.md) was written before the first crash on this build. It was corrected twice, both times before any crash on it, and says why. Its SHA-256 is `d978f72646734ceb6c29f4fbcb22b13c83266595c8cf9089b16c7f323f2fae50`. [How it goes on](PLAN-6.17-REST.md) was written after five judged crashes and before the others, and its SHA-256 is `91f25b1a348ce7bafe4a3e8901f64fc7f67596c6b3cd732820f9305e9a8fc309`. Together they asked for 15 crashes that count: 12 rounds with the small program of my tests, and 3 with everything installed. All 15 came out as they had to. Two trials and a control came with them. What the 3 do not show I saw only later: [the program that brought the machine back had the old reader](#with-everything-installed-the-old-reader-brought-the-machine-back). <!-- not a result: what the plan asked for, and the parts of it are below -->

### What my reader had to learn

Three things are different there, and a server without them would have been wrong or not protected:

- **PKRU.** The reader asks the kernel which of two functions it has, `kvm_load_guest_pkru` as on 7.0 or `kvm_load_guest_xsave_state` as on 6.17. With the second it takes PKRU from KVM's field. A kernel with both or with neither is refused.
- **A switch.** On 7.0 the reader wants KVM's switch `enable_mediated_pmu` to be off, because with it a machine can have the server's own performance counters. 6.17 cannot do that and has no such switch. The reader took the missing file for a fault, and no machine was protected. Now a missing switch is right when the kernel does not have the function `kvm_mediated_pmu_load` either.
- **Five registers.** A machine with a value in DEBUGCTL or in one of the last branches is refused by name, because this KVM would not give them back. Its owner reads `it has a value in the register 0x1db, and this kernel's KVM does not take it back`. A machine that never used them has 0 there and goes on.

On the two builds of 7.0 the reader says what it said before. I asked the old and the new one about 1,280 records that virtax's module had taken of machines with random values, 640 on each build, and about 128,000 copies of them in which I had changed something. What the two said was the same byte for byte. On records of 6.17 they differ, as they have to. <!-- not a result: a comparison of two programs, its files are not in this repository -->

The release `de53afe1b208` has none of this and refuses the build before it installs anything: `FAIL  kernel        6.17.0-42-generic (wanted: 7.0.0-*-generic of Ubuntu)`.

### With everything installed, the old reader brought the machine back

My reader is a library. It is compiled into `raise-state`, into `raise`, and into `raise-next`, the program that brings the machines back in the second Linux. In these crashes only `raise-state` had the three repairs:

| File | From | SHA-256 |
|---|---|---|
| `raise-state`, with the repairs | `5bbd5e8cdafc` | `fe435d66bcddd34858f2acd7825d29c486dad0577eddf8feab8b2b33ae48f850` |
| `raise/install/preflight.sh` | `5bbd5e8cdafc` | `740a1d17502e63eca9c24ab8f22ff444dccf3a442743cacaa8e5236e11f2e7b0` |
| `raise-next`, **without the repairs** | the build `6db2bdf1b09a` | `2effa47e10679eea5b606e9a298578329343c2e435dbd8c2436b5e66928e7969` |
| all other programs, `raise` and virtax's too | the build `6db2bdf1b09a` | in each round's `meta.json` |

So each machine got its PKRU from the wrong place there, and no judge could see it. The machine is a usual Linux, and it most likely had the same value as the server's programs. I saw this only after the crashes. A machine with an odd value in PKRU loses it under this very release: `installed-odd-617-control` in the next part shows that. What these crashes do show is that virtax's module, the image, the start of the second Linux and the way back work on this kernel. **They do not show the repaired reader.** The rounds with the second program do, see below: the program that brings the machine back there was built from `5bbd5e8cdafc`.

| Crash | Seed | Both judges | Went on | Silent for |
|---|---:|---|---|---:|
| [`installed-617-1`](installed-617-1/judged/) | 397862505 | PASS | yes | 1,488 ms <!-- fact: kernels-silence-installed-617-1 --> |
| [`installed-617-2`](installed-617-2/judged/) | 720732322 | PASS | yes | 1,332 ms <!-- fact: kernels-silence-installed-617-2 --> |
| [`installed-617-3`](installed-617-3/judged/) | 1639556988 | PASS | yes | 1,025 ms <!-- fact: kernels-silence-installed-617-3 --> |

A trial came before them, as the plan says: also PASS, silent for 1,718 ms, and in no number. <!-- not a result: the trial, its files are in trial-installed-617.tar.xz -->

`raise-state`, built again from the tree of this page, has the SHA-256 of the one above, `fe435d66bcdd...`. <!-- not a result: a checksum --> In a release that is made of this tree every program has the repaired reader.

### With everything installed, the repaired reader brought the machine back

[The plan of these](PLAN-6.17-INSTALLED.md) was written after the crashes above and before any of these, and its SHA-256 is `ed4cf6873a7d6cd3cc3a91519415a261975120ccf6c982094633e293c127b917`. The build is `6db2bdf1b09a` again, and now every program that has my reader inside is from the commit with the repairs:

| File | From | SHA-256 |
|---|---|---|
| `raise-state` | `5bbd5e8cdafc` | `fe435d66bcddd34858f2acd7825d29c486dad0577eddf8feab8b2b33ae48f850` |
| `raise-next`, which brings the machines back | `5bbd5e8cdafc` | `19e0db937433960df7a2ee396e1da7cc8016b9b9b9d4ba5d01d7ff43687ea95b` |
| `raise` | `5bbd5e8cdafc` | `616d56bb7cf6635b2b08e60615a6f27ad22e7827136f4f5b1438da18112b0453` |
| `raise/install/preflight.sh` | `5bbd5e8cdafc` | `740a1d17502e63eca9c24ab8f22ff444dccf3a442743cacaa8e5236e11f2e7b0` |
| all other programs, virtax's too | the build `6db2bdf1b09a` | in each round's `meta.json` |

First a machine was put on such a server that holds an odd value in 75 registers and names each one that comes back changed. It was made with `vx` and run by virtax's worker. Once the release was the one of the crashes above, and once this one:

| Series | Which reader brought it back | How it ended |
|---|---|---|
| [`installed-odd-617-control`](installed-odd-617-control.tar.xz) | the old one | 1 WRONG, and it had to be: PKRU came back changed and no other register |
| [`installed-odd-617`](installed-odd-617.tar.xz) | the repaired one | 1 RIGHT |

So the crashes above did have the fault, and this release does not. Two starts before these said nothing, and nothing was crashed in them: virtax made no machine. I had given those servers a kept region of 1 GiB, and the worker of `6db2bdf1b09a` counts what the server's own Linux uses as used in it. With 2 GiB, as in all crashes with everything installed, there was room.

Then three crashes as before:

| Crash | Seed | Both judges | Went on | Silent for |
|---|---:|---|---|---:|
| [`repaired-617-1`](repaired-617-1/judged/) | 1273718996 | PASS | yes | 1,612 ms <!-- fact: kernels-silence-repaired-617-1 --> |
| [`repaired-617-2`](repaired-617-2/judged/) | 1758240315 | PASS | yes | 1,009 ms <!-- fact: kernels-silence-repaired-617-2 --> |
| [`repaired-617-3`](repaired-617-3/judged/) | 51172292 | PASS | yes | 1,154 ms <!-- fact: kernels-silence-repaired-617-3 --> |

**The next release was crashed on this kernel too**, [see below](#the-release-0c6fcfa0f832-on-both-kernels). [What it had to show](PLAN-JOINED-6.17.md) was written before it was built, and the SHA-256 of that plan is `dac3e70120abf865c72563c304d654da721b2fc3d73f7a69a9bf5e14a17bfb03`. It is a crash with a usual Linux, by the first five points of the plan for `7.0.0-44`, and one with the machine that holds an odd value in 75 registers.

### With the second program

| Series | What was played | How it ended |
|---|---|---|
| [`trial-617`](trial-617.tar.xz) | one round before the first that counts | 1 RIGHT |
| [`control-617`](control-617.tar.xz) | a crash at the last step before the machine, **with a reader that looks for PKRU where 7.0 has it** | 1 WRONG, and it had to be: PKRU came back changed and no other register |
| [`refused-617`](refused-617.tar.xz) | a machine that holds values in the five registers | 1 RIGHT: it had to stay away, and the second Linux says why |
| [`places-617`](places-617.tar.xz) | the first three of the eleven kinds that were played on `7.0.0-44` | 1 RIGHT, 1 WRONG, 1 INCOMPLETE: the wrong one is the control, and the test broke off the other |
| [`places-617-rest`](places-617-rest.tar.xz) | the eight that were left, with the seeds that the plan had for them | 8 RIGHT |
| [`replays-617`](replays-617.tar.xz) | the one that was broken off, once more | 1 RIGHT |

**The control of the repair is the reason to believe the others.** It shows that these rounds see the very register that would have been silently wrong. Without the repair a machine went on with the server's PKRU, and named it.

The machine without a Linux holds 75 registers here and not 80: it leaves the five alone.

The series was interrupted twice, and not by a wrong round. After `control-617` the script that played it counted one verdict twice and stopped. And in the third round of `places-617` the server crashed, the second Linux came and the machine went on, but the test did not see the crash. It waits for the words "Kernel panic" on the server's serial console, and there were none. So this round has no verdict and is no success. It was played again. No round that had a verdict was.

**After a crash by an interrupt from outside (NMI), Linux 6.17 shows no panic on a serial console.** Linux 7.0 can write there from inside such an interrupt. Linux 6.17 keeps the words for later, and the second Linux begins before that. [What the console had](nmi-on-6.17.txt): the last line of the first Linux, then the start of the second one, which says `it ended for an NMI, which can be a person's order or an error of the hardware`. Now the test takes that line too, after such an interrupt alone.

| Kind | QEMU 8.2.2, 6.17.0-42-generic |
|---|---|
| `1-odd` | 1 of 1 |
| `1-odd-nmi` | 1 of 2 |
| `1-odd-at-entry` | 1 of 1 |
| `1-odd-at-left` | 1 of 1 |
| `1-odd-at-told` | 1 of 1 |
| `1-odd-at-back` | 1 of 1 |
| `1-odd-at-interrupt` | 1 of 1 |
| `1-odd-calls` | 1 of 1 |
| `1-busy-nmi` | 1 of 1 |
| `2-busy` | 1 of 1 |
| Held, and named in no control | none |
| RIGHT, but never with the last branches compared | none |

The tests were those of `5bbd5e8cdafc`, for `control-617` those of `408a4359f532`, for all that came after the second interruption those of `e3ee651fca6a`, and for the rounds with the repaired reader in every program and their control those of `ba6bb05131a7`. They are lab commits, kept in my private repository. The last of them is in this one too, [under another id](../../docs/COMMITS.md). In these rounds `raise`, `raise-first`, `raise-state` and the test's own program that brings the machine back were built from the commit that is named, so with the repaired reader, and for the control without the repair for PKRU. virtax's module, its monitor and its storage server were those of `6db2bdf1b09a`. `where.txt` of each series has the SHA-256 of each. Their files are packed [here](tests.tar.xz), with [the SHA-256 of each](tests.sha256).

## The release 0c6fcfa0f832 on both kernels

My programs changed after the crashes above. So the next release, made of commit `0c6fcfa0f832`, was crashed on both kernels as it is handed out: installed by its own installer, with no file of it changed. [The plan for 7.0.0-44](PLAN-JOINED.md) and [the one for 6.17.0-42](PLAN-JOINED-6.17.md) were written before that release was built.

| Round | Kernel | Machine | How it ended | Silent for |
|---|---|---|---|---:|
| [`joined-44-1`](joined-44-1/judged/) | `7.0.0-44-generic` | a usual Linux, with `run.py` | PASS from both judges, with its two controls | 3,921 ms <!-- fact: kernels-silence-joined-44-1 --> |
| [`installed-odd-44-joined`](installed-odd-44-joined.tar.xz) | `7.0.0-44-generic` | the machine that holds an odd value in 80 registers | 1 RIGHT | not measured |
| [`joined-617-1`](joined-617-1/judged/) | `6.17.0-42-generic` | a usual Linux, with `run.py` | PASS from both judges, with its two controls | 3,598 ms <!-- fact: kernels-silence-joined-617-1 --> |
| [`installed-odd-617-joined`](installed-odd-617-joined.tar.xz) | `6.17.0-42-generic` | the machine that holds an odd value in 75 registers | 1 RIGHT | not measured |

The machine went on in both of these crashes with `run.py`, and in the one on `7.0.0-56-generic` below. <!-- fact: kernels-went-on-qemu-0c6fcfa0-0c6fcfa0 --> The two other rounds are there because a usual Linux does not show it when the reader inside a release takes a register from the wrong place. **So this release, with its archive installed, was crashed on two builds of the kernel, `7.0.0-44-generic` and `6.17.0-42-generic`, and its machine went on whole each time.** That is one crash with a usual Linux and one with odd registers on each, and no rate. <!-- not a result: how many rounds the table above has -->

**The same on `7.0.0-56-generic`.** Before the release was handed on, the code of its commit, built anew, was crashed there 12 times. No machine of virtax was on that server, small programs stood in the machines' place. <!-- not a result: rounds that were played before this release was handed on, their files are not in this repository --> So its archive was crashed there too. [The plan](PLAN-JOINED-56.md) was written after the four rounds above and before these two, and its SHA-256 is `03ad58e2a4a257fb5a28aee8b2807cd714c6590af189b6adae937fb38da1969d`.

| Round | Kernel | Machine | How it ended | Silent for |
|---|---|---|---|---:|
| [`joined-56-1`](joined-56-1/judged/) | `7.0.0-56-generic` | a usual Linux, with `run.py` | PASS from both judges, with its two controls | 6,747 ms <!-- fact: kernels-silence-joined-56-1 --> |
| [`installed-odd-56-joined`](installed-odd-56-joined.tar.xz) | `7.0.0-56-generic` | the machine that holds an odd value in 80 registers | 1 RIGHT | not measured |

That is one crash with a usual Linux and one with odd registers there too, and no rate. **With them this release, as it is handed out, was crashed on all three builds of the kernel in its table, and its machine went on whole each time.** <!-- fact: kernels-went-on-qemu-0c6fcfa0-0c6fcfa0 -->

The silences stand there as they were measured. Each of the three was the first crash of its virtual server since that one's QEMU was started. [Another page](../again/first-crash/README.md) has what I know of such crashes.

**Why `joined-56-1` was silent for so long.** Of the 6,747 ms the machine was away for about 3.4 s. The caller's packets on one of its two connections were lost in that time, and its TCP repeated them only 3.3 s later. A new connection was answered 134 ms after the machine was back. <!-- not a result: read out of packets.pcap and events.jsonl of the round, tests/rounds/test_kernels.py does so again --> Why the packets were lost on one of the two and not on the other, these files do not say.

In the 123 captures of a crash that this repository had then, 88 connections had a question that was repeated at least twice and confirmed in the end. 10 of them, in 7 crashes, waited for a repeat that came after the machine was back. Two of those crashes were on the real server, with the older builds `35828c8be2ca` and `de53afe1b208`, so this wait is older than this build. <!-- not a result: counted in repeats.txt, tests/rounds/test_kernels.py reads each capture again --> [`repeats.txt`](repeats.txt) has a line for each of these connections, and [the numbers](../../docs/NUMBERS.md#how-long-callers-wait) say how TCP makes such waits.

[`joined.txt`](joined.txt) and [`joined-56.txt`](joined-56.txt) have the commit and the sum of the release, written before each server was started, and what the installer and `raise status` said. Each round's `meta.json` names every program with its SHA-256, and they are those of the list in the release. The tests were those of the same commit, which is in this repository.

## What these rounds cannot show

- All servers were virtual ones on one computer with an AMD EPYC 4345P. No real server ran another build than `7.0.0-56-generic`.
- On 6.17 a server that crashes in one of the few instructions between shutting out its interrupts and the machine, or between the machine and letting them in again, is not told apart from one that crashes elsewhere. There PKRU would be the wrong one. No round fell there.
- A kernel of another distribution, or of Ubuntu 26.04, was not tried. virtax itself takes any kernel from 6.17 on, and its installer names those of Amazon Linux 2023, of Fedora 43 and of Debian 13's backports (`installer/node/install-node.sh`). My check refuses all of them by their build.
- A server that keeps connections and no machines is taken on `7.0.0-*-generic` of Ubuntu alone. That part was not tried on 6.17.

## Ask the judges again

`python3 tests/rounds/again.py results/kernels --check` asks both judges about the twelve crashes with everything installed and compares what they say with [`again.txt`](again.txt).

`python3 -I tests/rounds/cpu/count.py <folder of a round>` judges a round of the second program from its raw files. `tests/rounds/test_registers.py` unpacks all of them, does that, and holds this page and the plans against what comes out. `tests/rounds/test_kernels.py` asks both judges about the two trials again.
