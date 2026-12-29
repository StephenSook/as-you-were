# As You Were

I made a rented virtax server's own Linux panic, the one under all its machines. **The virtual machine on it kept its memory, and a caller on another server got its next answer on the same TCP connection.** A second Linux, which was waiting in that server's own memory, took over and let the machine go on.

| The build that I hand in | Held | Lost, or did not pass |
| --- | --- | --- |
| [`4f9ad36f5f32`](https://github.com/StephenSook/as-you-were/commit/4f9ad36f5f3234b6e8500e0fad0476f4b300f45c) | [8 of 8](results/rented-8/README.md) crashes of a rented server in a row, <!-- fact: rented-8-row-held --> and [24 of 25](https://github.com/StephenSook/as-you-were/blob/2ad2d7fcb60447acd2ede561658d49f0ee803679/results/rented-10/README.md) that died in five other ways (my test broke off the other) | 100 in a row under load: [lost at the second](results/rented-9/README.md). Two servers of a cluster at once: [one lost its machines](https://github.com/StephenSook/as-you-were/blob/887bd85e65525e6d082f3c45ce773c514b6f236e/results/rented-cluster/README.md). 24 hours of crashes: [lost after 12 h 41 min](https://github.com/StephenSook/as-you-were/blob/340fbf28f82296d096cf3edfad43b393eb2d9d64/results/again/beacon/day/README.md), 1,082 of 1,083 held <!-- not a result: each is counted on its own page --> |

**This tree is that build:** `virtax/` and `raise/` are the files of that commit, but for 4 files of tests and examples. Most result pages call it `16489dd1d84f`, its id before I published it, [with the same files](docs/COMMITS.md). <!-- not a result: git diff --name-only of the two, held by tests/ci/test_one_crash.py --> With virtax alone the machines were lost in [3 of 3 crashes](results/rented-9/README.md#the-control-that-has-to-fail) of the same server. <!-- not a result: counted on that page -->

virtax can ["Move a running VM to another server; its IP addresses and open connections move with it."](https://virtax.dev/) That needs a Linux that works under the VM. My build keeps a running VM and its open connections when that Linux has crashed. It is no restore from a [point](docs/MORE-TESTS.md#beside-the-other-ways-to-go-on) or another copy. When the whole server is lost, it does not help.

<picture>
<source media="(max-width: 640px)" srcset="docs/pictures/moving-narrow.svg">
<img alt="Two panics of a real server's Linux, seen by a caller on another server. With virtax v0.1.19 alone the connection is lost: answer 672 is the last, the caller waits 68,465 ms, and a TCP reset comes later. With As You Were, build 59704e324c85, answer 637 comes 1,931 ms after answer 636, on the same TCP connection. The VM keeps running." src="docs/pictures/moving.svg"> <!-- not a result: read from the raw files of the two rounds by tests/pictures/moving.py -->
</picture>

The picture is of an [earlier build](docs/EARLIER-BUILDS.md). [The website](https://stephensook.github.io/as-you-were/) replays such a crash.

**In kernel terms.** The guest's pages lie in RAM that `memmap=` keeps from the server's Linux, so they cross the `kexec` where they are, with the guest's TCP sockets and virtio rings in them. At the panic the other processors save their registers in the NMI that stops them. The one that panicked saves its own and copies into that RAM what KVM holds of each vCPU, such as the VMCB and the local APIC. The state of the devices was written there while the guest ran. The second kernel checks that each processor stopped, and a new monitor puts that state into new vCPUs over the same pages. The guest keeps its `boot_id`, and its clock steps forward by the pause.

**No kernel patch.** The server keeps its Ubuntu kernel, and the second Linux starts from that same file in `/boot`. My kernel code is in [virtax's own module](virtax/worker/kernel): out of tree and unsigned, as with virtax alone. It sets ten `ftrace` hooks, three in the crash path and seven in KVM ([`still.c`](virtax/worker/kernel/c/still.c), [`crash.c`](virtax/worker/kernel/c/crash.c)), and probes on the tracepoints `kvm_entry` and `kvm_exit`. It finds KVM's fields [by the kernel's BTF](raise/state/src/btf.rs). <!-- not a result: counted in the two files, held by tests/rounds/test_readme.py -->

**The first of the eight crashes,** in ms from the NMI that stops the other processors ([its log](results/rented-8/row/second-linux.txt)): 973 the second kernel is up and virtax's worker knows of the machine, 1,426 the drives are there, 1,541 the network card, 1,570 the machine runs in its new monitor. The caller had its next answer 1,753 ms after the last one. <!-- not a result: one crash, held to its files by tests/rounds/test_readme.py -->

**Five words on this page**

- **Second Linux:** the server's own kernel once more. It waits in memory set aside, and starts when the first one dies.
- **`raise`:** my tool. It loads the second Linux and says whether the server is protected.
- **`/keep`:** a file system in memory that a crash leaves alone, with the list of open disk writes.
- **Point:** virtax's word for a snapshot of a machine.
- **Held:** the machine went on with its memory and its open connections. My counting programs decide it.

[The hard parts](docs/DESIGN.md#the-hard-parts) | [Nine faults I found in virtax](#faults-i-found-in-virtax) | [Try it](#try-it) | [What to read next](docs/README.md)

## Limits

- **The second Linux itself can fail, on a real server.** It lost [2 of 3 second crashes](results/rented-9/README.md) under load. The likely cause is [an interrupt that the dead Linux left unfinished](results/left-interrupt/README.md), and this build does not repair it. And in 2 of 82 comebacks that started both ports of an Intel E800 card at once, as this build does, [the card's driver](docs/LIMITS.md#a-fault-in-the-driver-ice) ended it. <!-- not a result: a count over several pages, to be counted again on the day of publishing -->
- **So restart a server soon after a crash.** To keep its machines: `vx machine hibernate`, restart the server as usual, `vx machine wake`. On virtual servers that kept the machine's memory in [4 of 4 rounds](results/hibernate-restart-wake/README.md), and the next crash was held. Callers may have to connect again. Not tried on a real server. <!-- not a result: uncounted rounds, their files are in that folder -->
- **A machine's own pages are not checked.** They have no checksum. If the dying kernel wrote into them, the machine goes on with that.
- **I ordered every crash that the machines had to live through.** On real servers with `echo c > /proc/sysrq-trigger`, the cleanest kind, but for [25 that died in five other ways](https://github.com/StephenSook/as-you-were/blob/2ad2d7fcb60447acd2ede561658d49f0ee803679/results/rented-10/README.md). <!-- not a result: how the crashes were made -->
- **Nothing goes on after a fatal hardware error,** lost power or a hard reset: the machines start from their disks.
- **The caller waits,** in the first row above for up to 3,392 ms. A client with a shorter time limit gives up before. <!-- fact: rented-8-row-silent -->
- **A machine can run twice** just after `vx machine back --silent`, until its server hears from the cluster.
- **Only AMD, and three kernel builds** of Ubuntu 24.04. Secure Boot, encrypted machines, crash dump tools and AVIC have to be off. virtax's installer switches AVIC on. What that costs I have not measured. <!-- not a result: what raise status asks for -->
- **The memory for kept machines has a fixed size,** set at the installation, which takes a restart. When it is full, a machine that needs one more page stands still.
- **It is virtax v0.1.19,** with [known faults of it](docs/LIMITS.md#faults-of-virtax-v0119-in-this-tree). Six releases came after it.

[All limits](docs/LIMITS.md), also [when `raise status` says yes and should say no](docs/LIMITS.md#where-raise-status-says-yes-and-should-say-no).

## How it works

<!-- made by tests/pictures/draw.py -->

<picture>
<source media="(max-width: 640px)" srcset="docs/pictures/how-narrow.svg">
<img alt="A drawing in three parts: before, the panic, after. A caller has one connection to the server through all three, with a pause at the panic. The server's Linux runs virtax while a second Linux waits, then it panics and jumps, then the second Linux runs virtax. One band of memory with the machines in it goes through all three." src="docs/pictures/how.svg">
</picture>

<!-- end of what draw.py made -->

If a processor does not report that it stopped, no machine is brought back. As You Were needs no second server and no copy, unlike [Remus and COLO](docs/MORE-TESTS.md#beside-the-other-ways-to-go-on), which survive the loss of a whole server.

[Code by step](docs/DESIGN.md#how-a-comeback-goes) | [What can stop it](docs/DESIGN.md#when-linux-panics)

## Built on virtax

virtax's guest kernel and first program are unchanged. [My changes](docs/HOOKS.md#what-i-changed-in-it) span 311 virtax files, 123 of them new. <!-- not a result: counted with git diff --numstat against the import --> Of virtax's own 5,270 Rust tests, 5,225 stand [unchanged](docs/TESTS.md#tests-i-kept-from-virtax). <!-- not a result: what tests/ci/theirs.py prints -->

- **Its kernel module** takes [a machine's pages](virtax/worker/kernel/c/page.c) from kept memory and writes down [each processor's state](virtax/worker/kernel/c/crash.c) at the panic.
- **Its monitor** keeps [a record](virtax/worker/vmm/src/keep/record.rs) of each device, and a [new one](virtax/worker/vmm/src/vm/mod.rs) goes on from it.
- **Its storage server** [waits for the drive](virtax/worker/storage/src/engine/store.rs) at a flush, and its [open requests](virtax/worker/storage/src/vhost/inflight.rs) survive.
- **Its worker** [takes back](virtax/worker/bin/src/work/raised.rs) the machines that went on. [`raise-net`](raise/net/src/taps.rs) calls virtax's own `tap` and `carry` for the network.

[What virtax gives in each, and what I built on it](docs/VIRTAX-CALLS.md#what-virtax-gives-and-what-i-add). Of [six proposed hooks](docs/HOOKS.md) I built [two](docs/hooks). The monitor's record [cannot become a hook](docs/HOOKS.md#what-cannot-become-a-hook) and would have to go into virtax.

## Faults I found in virtax

virtax's engineers confirmed all nine. I've seen them only in tests. On this one they wrote: ["Thank you for a precise report, with the cause. Confirmed with a test of our own: on main it read an older write in 6 to 25 of 160 places a run."](https://github.com/boxd-sh/virtax/issues/2024#issuecomment-8049487522) <!-- not a result: the words of virtax's makers -->

| Report | What went wrong | Repair in virtax |
| --- | --- | --- |
| [2024](https://github.com/boxd-sh/virtax/issues/2024) | When small writes to one disk wait for pool space, an older write can overwrite a newer confirmed one. | v0.1.21, [#2035](https://github.com/boxd-sh/virtax/pull/2035). I have [my own fix](virtax/worker/storage/src/engine/layer.rs#L1705). |

[All nine, with their repairs](docs/FAULTS.md). Six are repaired in virtax's releases, and I did not see [those six](results/reports-replayed/README.md) again on v0.1.25. <!-- not a result: uncounted runs, their files are in that folder -->

## The final test: the build that I hand in

The plans were public before their runs. A series that fails or is broken off keeps its row.

| Series | What came of it | Page |
|---|---|---|
| A rented server crashes eight times, with no restart between | **HELD,** 8 of 8. It was ready for the next crash 8.6 s after a panic at the latest. <!-- fact: rented-8-row-held, rented-8-row-protected --> | [The series](results/rented-8/README.md), with its plan |
| It dies in five other ways, such as an oops or a hang | **HELD** in 24 of 25, not in one: my own test stopped it too early, so what came of it is not known <!-- not a result: counted on its own page --> | [The rounds, with their plan](https://github.com/StephenSook/as-you-were/blob/2ad2d7fcb60447acd2ede561658d49f0ee803679/results/rented-10/README.md) |
| It was to crash 100 times under load, with no restart between | **LOST** at the second crash: the next second Linux stopped in its own start <!-- not a result: counted on its own page --> | [The row](results/rented-9/README.md) and [its likely cause](results/left-interrupt/README.md) |
| Two servers of one cluster crash at the same moment | **DID NOT PASS.** One server lost its machines: [the driver of its network card](docs/LIMITS.md#a-fault-in-the-driver-ice) ended the second Linux <!-- not a result: counted on its own page --> | [The run](https://github.com/StephenSook/as-you-were/blob/887bd85e65525e6d082f3c45ce773c514b6f236e/results/rented-cluster/README.md), [the plan](https://github.com/StephenSook/as-you-were/blob/5f855d6d95b8bab6c8a38e3296a3506e67f0c66c/results/rented-cluster/plan.txt), [what changed in it](https://github.com/StephenSook/as-you-were/tree/d8e87b217a241d17a1bc5e8063c9ed5b1209923f/results/rented-cluster) |
| A virtual server was to crash for 24 hours, with no restart between | **LOST** after 12 h 41 min, at crash 1,083. The machine did not look at its memory within 60 s. [2889](https://github.com/boxd-sh/virtax/issues/2889) is a measured lead to the cause, and no proof <!-- not a result: counted on its own page --> | [The row](https://github.com/StephenSook/as-you-were/blob/340fbf28f82296d096cf3edfad43b393eb2d9d64/results/again/beacon/day/README.md), [the plan](https://github.com/StephenSook/as-you-were/blob/b84f51e328ef16fe2ecf747c42bcbcd0ff7323c7/results/again/beacon/day-plan-3.txt) |
| virtax's own tests run in a machine while its virtual server crashes five times | **DID NOT PASS,** by its plan. All 4,703 in it passed through the crashes, but one [failed in the run with no crash](results/virtax-suite/README.md#the-test-that-failed-with-no-panic), so the two are not the same <!-- not a result: counted on its own page --> | [The runs](results/virtax-suite/README.md) |
| A language model's server crashes in the middle of its sentence | **DID NOT PASS** in round 1: the silence came in two parts. **HELD** in round 2, by a new plan, silent for 6.849 s <!-- not a result: two rounds, on their own pages --> | [Round 1](https://github.com/StephenSook/as-you-were/blob/0002b7961b0e07b51152268a827c807c5779d0b3/results/sentence/README.md), [round 2](https://github.com/StephenSook/as-you-were/blob/0002b7961b0e07b51152268a827c807c5779d0b3/results/sentence/ROUND-2.md) |

## More tests

**100 of 100 on another rented server.** With an earlier build, `de53afe1b208`, it panicked [100 times](results/rented-4/README.md), freshly restarted each time. The machine went on every time, and all 75,860 writes that it had confirmed when the panic showed on the server's console were on its disk. <!-- fact: rented-4-went-on-after-100, rented-4-confirmed-before-on-disk-metal-de53afe1-de53afe1 --> My [third count](results/rented-4/README.md#a-third-count-and-seven-rounds-that-it-does-not-decide) of the same rounds says so of 93 and leaves 7 undecided. <!-- not a result: second-count.txt, a count beside those two programs -->

**Kubernetes.** A server crashed under a small Kubernetes in two of its machines. In [3 of 3 rounds](results/k3s/README.md) its open sessions went on, and it saw no change of a node or a pod. <!-- fact: k3s-went-on-ours, k3s-kubernetes-saw-nothing-ours --> With virtax alone it was 0 of 3. <!-- fact: k3s-went-on-plain, k3s-kubernetes-saw-nothing-plain -->

[A database's COMMIT, a cluster, a row of a hundred, and how I tested](docs/MORE-TESTS.md) | [Beside virtax alone, and earlier builds](docs/EARLIER-BUILDS.md) | [All tests](docs/TESTS.md) | [All pictures](docs/pictures/README.md) | [Claims with their evidence](CLAIMS.md)

## On a day without a crash

Synced writes of 4096 bytes took **1.8 times as long** as with virtax alone, 258 and 228 microseconds against 130. <!-- fact: rented-cost-1-write-bytes, rented-cost-1-write-ratio, rented-cost-1-write-before-us, rented-cost-1-write-after-us, rented-cost-1-write-makers-us --> I reserved 13,120 MiB of 32 GiB at boot. <!-- not a result: server settings in server.txt --> [All costs](docs/NUMBERS.md#on-a-day-without-a-crash)

## Try it

```sh
git clone https://github.com/StephenSook/as-you-were.git && cd as-you-were && ./try
```

It needs x86-64 Linux with KVM, 9.4 GB of free memory and 11 GB of free disk. <!-- not a result: what ./try asks for, as docs/NUMBERS.md says --> Until my build is published, `./try` says so and runs only the half with virtax alone. [What it does](docs/NUMBERS.md#try-it) | [Install it on your server](docs/INSTALL.md)

Without a server, count the eight crashes of the build that I hand in again, from their raw files, with Python 3.12. It takes about a second and ends with `HELD`: <!-- not a result: the time of one PC -->

```sh
python3 tests/hundred/count.py results/rented-8/row
```

[Those of the 100-round build too, and a third count](docs/NUMBERS.md#count-the-crashes-again)

## How I built it

During the hackathon, from 21 December 2026 on, with AI coding agents under my direction. Changes had to pass tests, many written to fail first, and a second AI model reviewed the riskier ones. My work is what lies outside `virtax/`, and [my changes](docs/VIRTAX-IMPORT.md) in it. Not mine are virtax v0.1.19 by boxd in `virtax/`, three fonts, and lines of virtax that some files quote (`REUSE.toml`). [Licences](LICENSE)

## What is new

The idea is older than this project: Otherworld (2010) restarted a crashed kernel and ReHype (2011) a crashed hypervisor, each keeping what ran on it. [Earlier work](docs/DESIGN.md#earlier-work) says what each did and what I added for virtax. A US patent of Microsoft describes a recovery of this kind: ["In-place recovery of fatal system errors at virtualization hosts"](https://patents.google.com/patent/US12277040B2/en), US 12,277,040 B2, filed on 7 June 2023 and granted on 15 April 2025.
