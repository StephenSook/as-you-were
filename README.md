# As You Were

I made a rented virtax server's own Linux panic, the one under all its machines. **The virtual machine on it kept its memory, and a caller on another server got its next answer on the same TCP connection.** A second Linux, which was waiting in that server's own memory, took over and let the machine go on.

| Build | Where | What came of it |
| --- | --- | --- |
| **The one that I hand in**, [`16489dd1d84f`](docs/COMMITS.md) | A second rented server, no restart in between | [8 of 8 crashes in a row](results/rented-8/README.md) held. <!-- fact: rented-8-row-held --> A row of 100 under load was [lost at its second crash](results/rented-9/README.md) <!-- not a result: the length of a plan --> |
| The same | A virtual server, for half a day | [1,082 of 1,083](https://github.com/StephenSook/as-you-were/blob/340fbf28f82296d096cf3edfad43b393eb2d9d64/results/again/beacon/day/README.md) held, and the last one was lost <!-- not a result: counted on its own page --> |
| `de53afe1b208`, the 100-round build | The first rented server, restarted before each crash | [100 of 100](results/rented-4/README.md#what-100-of-100-can-show) held <!-- fact: rented-4-went-on-after-100 --> |
| virtax v0.1.19 alone | The first rented server | [0 of 3](results/rented-controls-2/README.md) held <!-- fact: rented-controls-2-went-on-metal-plain-59704e32 --> |

virtax can ["Move a running VM to another server; its IP addresses and open connections move with it."](https://virtax.dev/) That needs a Linux that works under the VM. My build keeps a running VM and its open connections when that Linux has crashed.

**This is no restore from a copy.** The same machine goes on from the crash itself, on the same server. When the whole server is lost, it does not help.

**In kernel terms.** The guest's pages lie in RAM that `memmap=` keeps from the server's Linux, so they cross the `kexec` where they are, with the guest's TCP sockets and virtio rings in them. At the panic the other processors save their live registers in the NMI that stops them, and the one that panicked saves its own and copies into that RAM what KVM holds of each vCPU, such as the VMCB and the local APIC. The state of the devices and the open disk requests were written there while the guest ran. The second kernel checks that each processor stopped, and a new monitor puts that state into new vCPUs over the same pages: the guest keeps its `boot_id`, and its clock steps forward by the pause.

[The website](https://stephensook.github.io/as-you-were/) replays one such crash at real speed, from its recording.

**100 of 100 on the rented server.** With the 100-round build its Linux then panicked [100 more times](results/rented-4/README.md), under four loads: idle, network traffic, disk writes, and six more machines. I ordered each panic, on a freshly restarted server with new, small machines. In each round two counting programs of mine followed one machine. It went on every time, as both say, and all 75,860 writes that it had confirmed when the panic showed on the server's console were still on its disk. <!-- fact: rented-4-went-on-after-100, rented-4-confirmed-before-on-disk-metal-de53afe1-de53afe1 --> My [third count](results/rented-4/README.md#a-third-count-and-seven-rounds-that-it-does-not-decide) of the same rounds says so of 93 and leaves 7 undecided: there the last answer from before the crash came late, so it cannot compare the machine's clock with the caller's. <!-- not a result: second-count.txt, a count beside those two programs -->
The caller heard nothing for 1,842 to 3,535 ms. The main crash results come from plans that were public before their runs: [this one](results/rented-4/before.md) [at 21:06 UTC](results/rented-4/README.md#what-was-done) on 26 December 2026, and the first of these crashes came at 21:27. <!-- fact: rented-4-silent-after-100 -->

Check the first of these crashes in four clicks: [the panic](https://github.com/StephenSook/as-you-were/blob/f3acbd55de671508f9f10b955ab347f07441e259/results/rented-4/h-001/console.txt#L4), [the machine's last answer before the silence](https://github.com/StephenSook/as-you-were/blob/f3acbd55de671508f9f10b955ab347f07441e259/results/rented-4/open/h-001/guest.jsonl#L318), [its next one 1,900 ms later, with the same `boot`](https://github.com/StephenSook/as-you-were/blob/f3acbd55de671508f9f10b955ab347f07441e259/results/rented-4/open/h-001/guest.jsonl#L319) and [the verdict](https://github.com/StephenSook/as-you-were/blob/f3acbd55de671508f9f10b955ab347f07441e259/results/rented-4/again.txt#L4). <!-- fact: rented-4-silence-h-001 -->

**Another test, on virtual servers: 100 crashes in a row.** One machine went through [100 crashes](results/hundred/README.md) of two virtual servers, and virtax moved it to the other server after each. With an earlier build it kept one start and the same two connections. On one of them the caller only listened. <!-- fact: hundred-held -->

<picture>
<source media="(max-width: 640px)" srcset="docs/pictures/moving-narrow.svg">
<img alt="Two panics of a real server's Linux, seen by a caller on another server. With virtax v0.1.19 alone the connection is lost: answer 672 is the last, the caller waits 68,465 ms, and a TCP reset comes later. With As You Were, build 59704e324c85, answer 637 comes 1,931 ms after answer 636, on the same TCP connection. The VM keeps running." src="docs/pictures/moving.svg"> <!-- not a result: read from the raw files of the two rounds by tests/pictures/moving.py -->
</picture>

The picture shows an [earlier build](#history-the-earlier-builds). Raw files: [virtax alone](results/rented-controls-2/README.md) | [As You Were](results/rented-2/README.md)

<picture>
<source media="(max-width: 640px)" srcset="docs/pictures/hundred-real-narrow.svg">
<img alt="One bar for each of the 100 crashes of the rented server, in four groups of 25 by load: idle, network traffic, disk writes, six more machines. A bar shows how long the caller heard nothing: 1,842 to 3,535 ms, half of them 2,121.5 ms or less. The machine went on after each crash." src="docs/pictures/hundred-real.svg"> <!-- fact: rented-4-went-on-after-100, rented-4-silent-after-100, rented-4-silent-half-after-100, rented-4-idle-after-100, rented-4-net-after-100, rented-4-disk-after-100, rented-4-eight-after-100 -->
</picture>

**What a panic costs today.** virtax's page on [a failed worker](https://docs.virtax.dev/setup/worker-failure) says: "Its machines can't be started on another worker, so you bring the worker back, and it starts its machines again." They start from their disks. What was only in memory is gone, and their callers' connections break. With my changes, in one Postgres test, an open [transaction](results/rented-commit-1/README.md) committed after such a panic. <!-- fact: rented-commit-1-went-on -->

**No custom kernel.** The server keeps its Ubuntu kernel, and the second Linux starts from that same kernel file in `/boot`. My kernel code is in [virtax's own module](virtax/worker/kernel). The installer sets memory aside for the machines and for the second Linux, which takes a restart. So far machines are protected on [three kernel builds](#limits) only. <!-- not a result: what the installer does, and a limit -->

[How it works](#how-it-works) | [The hard parts](docs/DESIGN.md#the-hard-parts) | [Changes to virtax](#built-on-virtax) | [Nine faults I found in it](#faults-i-found-in-virtax) | [More tests](#more-tests) | [Earlier builds](#history-the-earlier-builds) | [How I tested](#how-it-was-tested) | [Cost](#on-a-day-without-a-crash) | [Limits](#limits) | [Try it](#try-it)

**Three limits to know first.** After a fatal hardware error nothing goes on, and the machines start again from their disks. After `vx machine back --silent` a machine can run twice. And on a real server the second Linux itself can fail. It lost [2 of 3 second crashes](results/rented-9/README.md) under load. The likely cause is [an interrupt that the dead Linux left unfinished](results/left-interrupt/README.md), and this build does not repair it. And twice, in 57 comebacks that started both ports of an Intel E800 card at once, as this build does, [the card's driver](docs/LIMITS.md#a-fault-in-the-driver-ice) ended it. The machines were lost each time. So restart a server soon after a crash ([how to keep the machines](#limits)). [The other limits](#limits) <!-- not a result: counts of several pages, put together in docs/LIMITS.md -->

| If you have | Look at |
| --- | --- |
| a minute | The lines at the top, and [the 100 crashes of the rented server](results/rented-4/README.md) <!-- not a result: a reading time --> |
| five minutes | [How it works](#how-it-works), with its drawing <!-- not a result: a reading time --> |
| a quarter of an hour | [How I tested](#how-it-was-tested) and [the limits to know first](docs/LIMITS.md#what-to-know-first) <!-- not a result: a reading time --> |
| no server | [Count the crashes again](#try-it) from their saved files, on any computer with Python |

## On a real server

| After the panic | [virtax v0.1.19 alone](results/rented-controls-2/README.md) | [As You Were, build 59704e324c85](results/rented-2/README.md) |
| --- | --- | --- |
| Machine went on | 0 of 3 crashes. It restarted from disk | 3 of 3 crashes <!-- fact: rented-controls-2-went-on-metal-plain-59704e32, rented-2-went-on-metal-59704e32-59704e32 --> |
| The open connection | Reset | Kept, and silent for [1,931, 2,029 and 2,019 ms](docs/NUMBERS.md#what-is-in-the-two-seconds-of-silence) <!-- fact: rented-2-silence-b-1, rented-2-silence-b-2, rented-2-silence-b-3 --> |
| A new connection: from the order to crash to its first answer | 65,061 to 68,384 ms <!-- not a result: new_connection_ms of the three controls, held to their files by tests/rounds/test_readme.py --> | 2,533 to 2,535 ms <!-- fact: rented-2-new-b-3, rented-2-new-b-2 --> |
| Confirmed writes found on disk | 0 of 1,044 | 920 of 920 <!-- fact: rented-controls-2-confirmed-before-on-disk-metal-plain-59704e32, rented-2-confirmed-before-on-disk-metal-59704e32-59704e32 --> |

The controls ran beside this build, and none beside the 100-round build. [Three more](results/rented-9/README.md#the-control-that-has-to-fail) ran beside the one that I hand in, and both machines were lost each time.

With virtax v0.1.24 alone a machine was lost as well, in [4 of 4 judged rounds](results/github-plain-0.1.24/README.md) on virtual servers, <!-- fact: plain-0.1.24-lost --> and with v0.1.25 in [one crash](https://github.com/StephenSook/as-you-were/blob/355b43b9f483222e79af3ac27fbfe2ea2d7b5105/results/lab-plain-0.1.25/README.md).

In ten rounds of the 100-round build another machine had a connection from before the crash. [10 of 10](results/rented-4/README.md#the-old-connections) still answered ten minutes later. <!-- fact: rented-4-old-went-on -->

<details>
<summary>Both crashes as a still picture, the right one to its last answer</summary>

<!-- made by tests/pictures/draw.py -->

<picture>
<source media="(max-width: 640px)" srcset="docs/pictures/contrast-narrow.svg">
<img alt="The answers of one machine to a caller on another server. With virtax alone they stop at 672 when the server's Linux panics, and the connection is reset. With As You Were they stop at 636 for 1,931 ms, go on with 637 and rise to 1,494." src="docs/pictures/contrast.svg"> <!-- fact: rented-2-silence-b-1 -->
</picture>

<!-- end of what draw.py made -->

</details>

The writes span a few seconds, and [older ones survived](results/rented-controls-2/README.md) in a longer test. By [design](https://docs.virtax.dev/internals/storage#writes-and-flushes), a virtax flush can return before the write reaches the drive. With `/keep`, As You Were waits for the drive. [What that costs](#on-a-day-without-a-crash)

In [one Postgres test on that server](results/rented-commit-1/README.md), my program sent `COMMIT` one second after the order to crash. The same process answered 1.781 s later in the same transaction. <!-- fact: rented-commit-1-waited-s, rented-commit-1-sent-after-order-s, rented-commit-1-went-on -->

<details>
<summary>Two psql sessions on virtual servers, with and without my changes</summary>

<!-- made by tests/pictures/draw.py -->

<picture>
<source media="(max-width: 640px)" srcset="docs/pictures/commit-narrow.svg">
<img alt="Two sessions of psql in which the same is typed while the Linux of the machine's server panics. With virtax v0.1.19 alone COMMIT gets no answer: the connection is lost 7.49 s after the panic, and psql says that it is not connected to a database. With As You Were COMMIT is answered 1.14 s after the panic, and the row is there, with the same transaction, 732, and the same process, 55." src="docs/pictures/commit.svg"> <!-- not a result: two sessions, read from their recordings -->
</picture>

<!-- end of what draw.py made -->

Recordings: [virtax alone](results/psql-pair/plain/psql.cast), [As You Were](results/psql-pair/ours/psql.cast).

</details>

These crashes and the Postgres test ran on a build that misses [a processor that stops too late](results/late-stop/README.md). Later builds check for it.

## How it works

<!-- made by tests/pictures/draw.py -->

<picture>
<source media="(max-width: 640px)" srcset="docs/pictures/how-narrow.svg">
<img alt="A drawing in three parts: before, the panic, after. A caller has one connection to the server through all three, with a pause at the panic. The server's Linux runs virtax while a second Linux waits, then it panics and jumps, then the second Linux runs virtax. One band of memory with the machines in it goes through all three." src="docs/pictures/how.svg">
</picture>

<!-- end of what draw.py made -->

**No spare server for the recovery itself, and no copy.** The machine's memory stays where it is. There is no second copy of it, and no other server has to stand by. [Remus](https://www.usenix.org/conference/nsdi-08/remus-high-availability-asynchronous-virtual-machine-replication) (2008) keeps a copy up to date on a second server, and that survives even the loss of the first one. But it holds back what a machine sends until the copy has caught up, so every answer waits, crash or not. [COLO](https://doi.org/10.1145/2523616.2523630) (2013) runs a second copy on the same requests. That survives it too, and takes a second machine's memory and processors. As You Were needs the same server, with its power on. To keep the machine through the restart that comes later, you need a [second server](#limits).

**Three ways to go on.** virtax can also save a machine at one instant, a point, and start a new machine from the last one on another server.

| After the panic | The machine's memory | Its open connection | What it did since the last point |
| --- | --- | --- | --- |
| [virtax alone](results/rented-controls-2/README.md) | Gone. It went on in 0 of 3 crashes and started again from its disk <!-- fact: rented-controls-2-went-on-metal-plain-59704e32 --> | Lost | No point was made. Of the writes confirmed in the last seconds, 0 of 1,044 were on its disk <!-- fact: rented-controls-2-confirmed-before-on-disk-metal-plain-59704e32 --> |
| [The last point](results/points/README.md), one made every 10 s <!-- not a result: a setting of the test --> | As it was at the point, in a new machine, in 3 of 3 rounds <!-- fact: points-again-10s-list-went-on --> | Reset. It went on in 0 of 3 rounds <!-- fact: points-again-10s-list-connection-went-on --> | Gone: up to 505 answers that callers had, and up to 174 synced lines <!-- fact: points-again-10s-list-answers-gone, points-again-10s-list-writes-gone --> |
| [My build](results/points/README.md), without points | As it was at the panic, in 2 of 2 rounds and 1 of 1 <!-- fact: points-rounds-ours-went-on, points-again-ours-went-on --> | Went on in 2 of 2 rounds and 1 of 1 <!-- fact: points-rounds-ours-connection-went-on, points-again-ours-connection-went-on --> | Nothing gone: 0 answers and 0 lines <!-- fact: points-rounds-ours-answers-gone, points-rounds-ours-writes-gone, points-again-ours-answers-gone, points-again-ours-writes-gone --> |

The first row is from the rented server, the other two from virtual ones, the points with v0.1.21. There the synced lines that the new machine lacked were still on the first one's disk. <!-- not a result: where each row is from -->

**Processors.** Each saves its registers itself, because KVM's copy can be stale. If one does not report that it stopped, no machine is brought back. Every panic in my tests was ordered, so I cannot say how often a real one leaves such a processor.

**Disk.** A drive can finish a write just before the panic, while the machine still waits for the answer. The storage server can then [repeat the write](docs/ONE-WRITE.md) and publish one answer.

**Network.** As You Were holds back TCP resets while it rebuilds the way to the caller.

[Code by step](docs/DESIGN.md#how-a-comeback-goes) | [What can stop recovery](docs/DESIGN.md#when-linux-panics)

## Built on virtax

virtax's guest kernel and first program are unchanged, and I use `vx` to create, move and reach the machines. In this tree, [my changes](docs/HOOKS.md#what-i-changed-in-it) span 311 virtax files, 123 of them new. <!-- not a result: counted with git diff --numstat against the import -->

| Part | virtax gives | I add |
| --- | --- | --- |
| Kernel module | A machine's pages, out of the server's ordinary memory | [Pages](virtax/worker/kernel/c/page.c) from kept memory, and [each processor's state](virtax/worker/kernel/c/crash.c) at the panic. It hooks KVM's `kvm_entry` and `kvm_exit`. |
| Monitor | A machine's devices, and a way to go on from a state that was saved while Linux worked | [A record](virtax/worker/vmm/src/keep/record.rs) of each change to a device, so that a [new monitor](virtax/worker/vmm/src/vm/mod.rs) goes on where the old one stopped |
| Storage | The disk. A flush can return before the write is on a drive | With `/keep`, it [waits for the local drive](virtax/worker/storage/src/engine/store.rs), and the [list of open requests](virtax/worker/storage/src/vhost/inflight.rs) survives the panic |
| Network | [`Network::tap`](virtax/worker/network/src/network.rs#L948) gives the machine its card, and `Network::carry_for` carries connections in a move | [`raise-net`](raise/net/src/taps.rs) calls `tap` and `carry`, the short form of `carry_for`, after a panic |
| Worker | It finds machines that still run when it is started again | It [takes back](virtax/worker/bin/src/work/raised.rs) machines that came back from a panic, and starts none of them again |
| [`vx`](virtax/cli/src/machine.rs) | `vx machine back --silent` takes a machine back from a server that is down | It [asks the cluster](#limits) first |

Of virtax's own 5,270 Rust tests, 5,225 stand unchanged in this tree. I changed 45 and removed none: [which, and why](docs/TESTS.md#tests-i-kept-from-virtax). In the [public CI run](https://github.com/StephenSook/as-you-were/actions/runs/51874273681) of the 100-round build the `suite` jobs ran 4,975 of the 5,270 on my build, and none failed. [The other 295](tests/ci/ran.txt) did not run there: virtax itself marks 234 as ignored, 58 were not in that build, and I left out 3 that need a quiet computer. <!-- not a result: what tests/ci/ran.py read in the logs of that run --> In [a clone](#try-it), `python3 tests/ci/theirs.py` counts virtax's tests. <!-- not a result: what tests/ci/theirs.py prints -->

[Each call and what breaks without it](docs/VIRTAX-CALLS.md). Of [six proposed hooks](docs/HOOKS.md), I built [two as separate patches](docs/hooks) and [tried them](results/two-hooks/README.md) on one virtual server with virtax v0.1.19.

**What virtax would have to take in.** What the monitor writes down of each device, and two smaller parts, [cannot become a hook](docs/HOOKS.md#what-cannot-become-a-hook) and would have to go into virtax itself. The second Linux, its installer and `raise` stay outside. My code reads KVM's own structs. It finds each field [by its name](raise/state/src/btf.rs) in the kernel's type information (BTF), and [refuses](raise/state/src/kernels.rs) a build of the kernel, `kvm` or `kvm_amd` that it was not tried with: [three](#limits) were. <!-- not a result: the list in raise/state/src/kernels.rs -->

## Faults I found in virtax

virtax's engineers confirmed all nine. I've seen them only in tests.

| Report | What went wrong | Repair in virtax |
| --- | --- | --- |
| [2024](https://github.com/boxd-sh/virtax/issues/2024) | When small writes to one disk wait for pool space, an older write can overwrite a newer confirmed one. | v0.1.21, [#2035](https://github.com/boxd-sh/virtax/pull/2035). I have [my own fix](virtax/worker/storage/src/engine/layer.rs#L1705). |
| [2057](https://github.com/boxd-sh/virtax/issues/2057) | If the cluster misses a disk freeze, later flushed writes can read as zeros after virtax's storage server and worker restart. | v0.1.21, [#2060](https://github.com/boxd-sh/virtax/pull/2060), which I took over. |
| [2069](https://github.com/boxd-sh/virtax/issues/2069) | Both checkpoint reads fail, yet the disk opens. Most blocks read as zeros. | v0.1.22, [#2073](https://github.com/boxd-sh/virtax/pull/2073) |
| [2164](https://github.com/boxd-sh/virtax/issues/2164) | A restarting worker releases a running machine's disk if its monitor answers too late. | v0.1.22, [#2173](https://github.com/boxd-sh/virtax/pull/2173). [Disk released](results/silent-monitor-2/README.md) in 5 of 5 tests before, none of 5 after. <!-- fact: silent-monitor-before-let-go, silent-monitor-repair-let-go --> |
| [2172](https://github.com/boxd-sh/virtax/issues/2172) | After a move, restarting the old server can [reset an outbound connection](results/outbound-reset/README.md). | First step in v0.1.22, [#2182](https://github.com/boxd-sh/virtax/pull/2182). The second isn't built, so a download can still end. |
| [2199](https://github.com/boxd-sh/virtax/issues/2199) | At startup udev can overwrite the worker's network device address and cut off outside replies. | v0.1.22, [#2217](https://github.com/boxd-sh/virtax/pull/2217). [My fix](results/net/README.md#the-hardware-address-of-the-workers-device) |
| [2370](https://github.com/boxd-sh/virtax/issues/2370) | `vx machine create --wait` can wait forever when the control node it asks first isn't the leader. [Where a command did not come back](results/points/README.md). | [v0.1.23](https://github.com/boxd-sh/virtax/releases/tag/v0.1.23) |
| [2842](https://github.com/boxd-sh/virtax/issues/2842) | When a worker's program ends in the middle of a move, the old copy that it had paused can later run again, on a disk that is newer than the copy. | Confirmed. My build ends the old copy in two of three cases, [not in the third](docs/LIMITS.md#faults-of-virtax-v0119-in-this-tree). The fix comes in a coming release. |
| [2889](https://github.com/boxd-sh/virtax/issues/2889) | Each hibernate and wake leaves one connection open in the machine's init. When init runs out of open files, it stops answering. | Confirmed. [My tree has it too](docs/LIMITS.md#faults-of-virtax-v0119-in-this-tree). The fix comes in a coming release. |

I also [corrected report 2062](https://github.com/boxd-sh/virtax/issues/2062) because it [claimed too much](results/disk-replugged/README.md), and virtax's makers agree. On v0.1.25 I did not see [five of the first seven](results/reports-replayed/README.md) again. <!-- not a result: uncounted runs, their files are in that folder -->

## The final test: the build that I hand in

These series play the build that I hand in, [`16489dd1d84f`](docs/COMMITS.md), a lab commit, not public under this id. Apart from the first rows at the top, every other result with my changes on this page is of another build. A series that fails or is broken off keeps its row.

| Series | Counted | Page |
|---|---|---|
| One virtual server was to crash for 24 hours, with no restart in between | **Lost after 12 h 41 min,** on 28 December at 18:41:25 UTC. After crash 1,083 the machine did not look at its memory within 60 s. [2889](https://github.com/boxd-sh/virtax/issues/2889) is a measured lead to the cause, and no proof <!-- not a result: counted on its own page --> | [The row](https://github.com/StephenSook/as-you-were/blob/340fbf28f82296d096cf3edfad43b393eb2d9d64/results/again/beacon/day/README.md), [the plan](https://github.com/StephenSook/as-you-were/blob/b84f51e328ef16fe2ecf747c42bcbcd0ff7323c7/results/again/beacon/day-plan-3.txt), public before the first crash |
| Two rented servers of one cluster crash at the same moment, while the third stays up | **Did not pass.** In the first counted run the machines of one server went on, and those of the other were lost: [its second Linux stopped](docs/LIMITS.md#a-fault-in-the-driver-ice) in the driver of its network card. The same came once more on 29 December, in a trial of a later build. By the plan no other run was played | [The run](https://github.com/StephenSook/as-you-were/blob/suite/rented-cluster-plan/results/rented-cluster/README.md), [the plan](https://github.com/StephenSook/as-you-were/blob/5f855d6d95b8bab6c8a38e3296a3506e67f0c66c/results/rented-cluster/plan.txt) and [what changed in it](https://github.com/StephenSook/as-you-were/tree/d8e87b217a241d17a1bc5e8063c9ed5b1209923f/results/rented-cluster), public before the first counted crash |
| One rented server crashes eight times, with no restart between | It held 8 of 8, and was ready for the next crash 8.6 s after a panic at the latest. <!-- fact: rented-8-row-held, rented-8-row-protected --> Without that step the second crash took the machine. About 80 minutes before, in the series above, it had failed to come back <!-- not a result: two times of one day --> | [The series](results/rented-8/README.md), with its plan |
| The same server was to crash 100 times under load, with no restart between | **Lost at the second crash:** the next second Linux stopped in its own start. With virtax alone the machines were lost in 3 of 3 crashes <!-- not a result: counted on its own page --> | [The row](results/rented-9/README.md) and [its likely cause](results/left-interrupt/README.md) |
| virtax's own tests run in a machine while its virtual server crashes five times | All 4,703 passed. That is another count than [above](#built-on-virtax): 4,677 of the 5,270, some in two programs. By the plan the result is **not the same** as with no crash: one of them [failed there](results/virtax-suite/README.md#the-test-that-failed-with-no-panic) <!-- not a result: counted on its own page --> | [The runs](results/virtax-suite/README.md) |
| A language model answers, and its virtual server crashes in the middle of a sentence | First round: **not as expected**, the silence came in two parts. Second round, by a new plan: it went on after 6.849 s. In both the answer came to its end on the same connection. With virtax alone it stopped both times <!-- not a result: two rounds and two controls, on their own pages --> | [Round 1](https://github.com/StephenSook/as-you-were/blob/0002b7961b0e07b51152268a827c807c5779d0b3/results/sentence/README.md), [round 2](https://github.com/StephenSook/as-you-were/blob/0002b7961b0e07b51152268a827c807c5779d0b3/results/sentence/ROUND-2.md) |

## More tests

**Kubernetes.** virtax plans apps such as ["managed databases, managed Kubernetes and AI sandboxes"](https://github.com/boxd-sh/virtax/blob/v0.1.21/README.md?plain=1#L245). I ran a small Kubernetes (K3s) in two machines of one virtual server and crashed the server's Linux. In [3 of 3 rounds](results/k3s/README.md) the open sessions of `psql`, `redis-cli` and `curl` went on, no container was started again, and Kubernetes saw no change of a node or a pod. <!-- fact: k3s-went-on-ours, k3s-kubernetes-saw-nothing-ours -->
With virtax alone it was 0 of 3. Kubernetes got well by itself in about half a minute, but every container was started again, and what was open or in memory was gone. <!-- fact: k3s-went-on-plain, k3s-kubernetes-saw-nothing-plain -->

**A database's COMMIT.** Postgres answered COMMIT, and that answer itself crashed a virtual server's Linux. With the 100-round build, in [20 of 20 rounds](results/commit/README.md) the same connection still had the row, the transaction that was open during the crash could be committed, and the row was there when the server started from its drive alone. <!-- fact: commit-ours-connection, commit-ours-open-one, commit-ours-drive -->
With virtax alone it was 0 of 5 for all three: the machine starts anew, and by [design](https://docs.virtax.dev/internals/storage#writes-and-flushes) a confirmed write can still be in the server's memory. <!-- fact: commit-plain-connection, commit-plain-open-one, commit-plain-drive -->

**Virtual cluster.** When all three nodes panicked within one second, 24 of 24 machines went on with the build `59704e324c85`, and all three control nodes then [named the same cluster](docs/CLUSTER-TEST.md#with-my-build-what-the-crash-does) as before. With virtax alone, 0 of 24 did. The fourth server, with shared storage, stayed up. [The controls ran on another computer](docs/TESTS.md#a-cluster-of-three). <!-- fact: three-59704e324-all-went-on, cluster-plain-old-went-on -->

**A hundred crashes in a row.** In [the series of the top](results/hundred/README.md), with both servers on one computer, the machine was silent for 3.057 s at the longest. <!-- fact: hundred-listens-silent-s -->

<picture>
<source media="(max-width: 640px)" srcset="docs/pictures/hundred-strip-narrow.svg">
<img alt="Two bars for each of 100 crashes, one for the connection that asks and one for the one that only listens: how long no line came. The longest are at crash 2, with 2.937 s and 3.057 s. Both connections stayed open." src="docs/pictures/hundred-strip.svg"> <!-- fact: hundred-held, hundred-asks-silent-s, hundred-listens-silent-s -->
</picture>

I crashed the **rented server** four times with [eight machines at once](results/rented-traps-1/README.md). Across those runs 32 of 32 machines resumed. In the three without a planted fault, 24 of 24 also caught every hardware breakpoint. <!-- fact: rented-traps-1-went-on, rented-traps-1-whole -->
With a later build, [one more such crash](results/rented-traps-2/README.md): 8 of 8 resumed and caught every one. <!-- fact: rented-traps-2-went-on, rented-traps-2-whole -->

[Test tables and controls](docs/TESTS.md) | [Builds and raw files](docs/NUMBERS.md) | [Power cuts on virtual servers](results/disk-forgets-2/README.md) | [All pictures](docs/pictures/README.md)

## History: the earlier builds

**Which build.** The 100 crashes of the rented server and the Kubernetes test: the 100-round build, `de53afe1b208`. The moving picture, the comparison with virtax alone and the Postgres test on that server: `59704e324c85`, a build from before it. The 100 crashes in a row: `56b716047fa7`, also from before it. [All the others](docs/NUMBERS.md#which-build-each-one-is-from). <!-- fact: rented-4-went-on-after-100, hundred-held -->

On [GitHub's virtual servers](results/github-ours/README.md), my earlier build `9f075e0ac7ff` kept the machine and connection after 21 of 22 judged crashes. Another 11 ended without a verdict. <!-- fact: ours-public-carried-on --> <!-- fact: ours-public-not-judged -->
In the lost round the machine went on, but [the connection stopped answering](docs/TESTS.md#how-long-the-machines-and-connections-lasted) 19.7 s after the crash. I don't know why. I could have missed a later loss. <!-- fact: ours-public-lost, ours-public-lost-silent-after -->

<details>
<summary>How long callers waited on the connections I recorded</summary>

<!-- made by tests/pictures/draw.py -->

<picture>
<source media="(max-width: 640px)" srcset="docs/pictures/silences-narrow.svg">
<img alt="How long nothing came over each open connection when its server's Linux panicked. With virtax alone 35 lines, 31 of 6,667 to 14,816 ms and 4 of 65,461 to 68,867 ms, each lost. With As You Were 83 lines of 1,253 to 5,554 ms, and each went on." src="docs/pictures/silences.svg"> <!-- not a result: counted from the raw files -->
</picture>

The film shows those of one build, 59704e324c85: 39 of these 83, and 32 of the 35 with virtax alone. <!-- not a result: counted from the raw files -->

<!-- end of what draw.py made -->

[Which rounds the picture includes](docs/pictures/README.md#silences)

</details>

<details>
<summary>One virtual server, earlier builds</summary>

<!-- made by tests/rounds/arms.py readme -->

| When the server's Linux crashes                            | with virtax v0.1.19 alone | with As You Were, build 00354d0e3820 |
|------------------------------------------------------------|---------------------------|--------------------------------------|
| The open connection is                                     | reset                     | kept                                 |
| The machine                                                | starts anew               | goes on                              |
| A value that was only in its memory is                     | gone                      | kept                                 |
| Writes confirmed before the crash and on the disk after it | 0 of 117                  | 188 of 188                           <!-- fact: control-plain-confirmed-before-on-disk, vx-confirmed-before-on-disk-qemu-00354d0e-00354d0e --> |
| Longest silence on the open connection, in seconds         | for good                  | 1.9 to 2.6                           |
| Seconds until it answers a new connection                  | 12.7 to 13.5              | -                                    |
| Rounds counted                                             | 3                         | 5                                    |

With my build 35828c8be2ca the open sessions of psql, redis-cli and curl went on after 3 of 3 crashes, and with virtax alone after 0 of 3. <!-- fact: stock-went-on-plain, stock-went-on-ours -->

<!-- end of what arms.py made -->

[Six other stock images](results/images/README.md) went through one crash each with a later build: nginx, MySQL, memcached, Vault, Node.js and Java. 6 of 6 kept their client's connection, and those that keep something in memory still had it. With virtax alone 0 of 6 did. Node.js and Java ran a few lines of mine. <!-- fact: images-1-went-on, images-plain-1-went-on -->

[How the two tests differ](docs/NUMBERS.md#what-the-table-of-virtual-servers-leaves-out)

</details>

## How it was tested

I published the [plan](results/rented-2/before.md) before the first panic of the table above, and show all eight runs: three with my build, three with virtax alone, and two with a part of mine left out. One control was [started twice](results/rented-controls-2/README.md), because my own script stopped its first start before the order to crash. Two counting programs of mine, one in Python and one in Go, agreed on which machines resumed.

I left out the kept disk once and the processor record once. `raise status` warned me before both panics. The machine resumed in [0 of 2 controls](results/rented-controls-2/README.md). <!-- fact: rented-controls-2-went-on-metal-59704e32-59704e32 -->

I planted 50 kinds of faults. In 26 of them a check missed one at least once, and [the table](docs/PLANTED.md) begins with those. <!-- not a result: the rows of that table, held to it by tests/rounds/test_planted_faults.py -->

[Plan and independent count](docs/TESTS.md#how-i-counted-the-crashes) | [A lost connection](#history-the-earlier-builds) | [Evidence for the main claims](CLAIMS.md)

## On a day without a crash

- **Synced writes** of 4096 bytes took **1.8 times as long** as with virtax alone. Median times were 258 and 228 microseconds against 130 microseconds. <!-- fact: rented-cost-1-write-bytes, rented-cost-1-write-ratio, rented-cost-1-write-before-us, rented-cost-1-write-after-us, rented-cost-1-write-makers-us -->
- **Slow writes.** With my build, 67 of 36,000 took over a millisecond. With virtax alone, none of 18,000 did. My longest took 43 milliseconds. <!-- fact: rented-cost-1-write-over-1-ms, rented-cost-1-write-longest-ms, rented-cost-1-write-makers-over-1-ms -->
- **A CPUID exit and return** took **1.06 times as long**. I timed only that kind of exit. <!-- fact: rented-cost-1-exit-ratio -->
- **Memory.** I reserved 13,120 MiB of 32 GiB at boot, including 10 GiB of kept memory and 2,880 MiB for the second Linux. <!-- not a result: server settings in server.txt -->

Waiting for the drive may explain the slower writes. I [didn't measure that wait separately](results/rented-cost-1/README.md). With [a later build](results/rented-cost-2/README.md) a synced write took 1.716 times as long for a machine that is not kept, and 1.748 times for one that is. <!-- fact: rented-cost-2-write-sync-stock, rented-cost-2-write-keep-stock -->

[All of these, and replies](docs/NUMBERS.md#on-a-day-without-a-crash)

## Limits

- **After a fatal hardware error** nothing goes on, because the processor's state can be damaged then. [I tried it](results/hardware-refusal/README.md) on virtual servers. The 100-round build still [goes on](results/machine-check/README.md).
- With `vx machine back --silent` just after a panic, **a machine can run twice** until its server hears from the cluster. My [`vx`](virtax/cli/src/machine.rs) refuses while the cluster calls the server alive, but goes ahead when the cluster does not answer.
- **After recovery** the server takes the old Linux's memory and loads the next second Linux. Until then `raise status` reports no protection, and a second crash ends the machines. Some servers cannot do this and need a restart, which ends the machines still there. `raise status` says why.
- **The caller waits,** on the real server for [1,842 to 3,535 ms](results/rented-4/README.md) in the 100 crashes. A client or a health check with a shorter time limit gives up before. <!-- fact: rented-4-silent-after-100 -->
- [**Move the machine away**](docs/INSTALL.md#after-a-crash) before restarting and bring it home afterwards. In [3 of 3 virtual runs](results/away/README.md), one machine that wrote little kept its caller's connection throughout. I have not tried it on a real server. <!-- fact: away-ours-59704e324-went-on -->
- **To get a clean server again without losing the machines:** `vx machine hibernate`, restart the server as usual, `vx machine wake`. On virtual servers that kept the machine's memory in [4 of 4 rounds](results/hibernate-restart-wake/README.md), and the next crash was held. Callers may have to connect again. Not tried on a real server. <!-- not a result: uncounted rounds, their files are in that folder -->
- **Hard resets and power cuts** make machines start again from disk, as with virtax alone.
- **Connections through virtax's own channel** (`vx run`, `vx ssh`) and `vx host` end.
- **Kept memory can run out.** It can be [promised to more machines than fit](docs/LIMITS.md#how-many-machines-fit-into-the-kept-memory). Then a machine that needs one more page stands still, and is shown as running, until another gives memory back.
- **A panic leaves no crash dump:** the second Linux waits in its place. After a crash one command prints why Linux died, with the call trace, while the machines run on ([an example](results/last-words/README.md)).

**Where I tested**

- I ordered the panics on **one real server**, a freshly started AMD EPYC 4245P with one to nine small, single-disk machines. Later I crashed it and [a second one of its kind](#the-final-test-the-build-that-i-hand-in). The other crash tests used virtual servers: a machine with three disks [went through 3 of 3 crashes](results/three-disks/README.md). On one of them, [32 of 32 machines](results/dozens/README.md) went on after one crash of a later build, silent for 7,412 ms at the longest. In a round before it, 13 of 32 stopped half a minute later: the storage pool was full. With dozens of machines on a real server I don't know. <!-- fact: three-disks-went-on, dozens-2-went-on, dozens-2-pause-ms, dozens-1-stopped-later -->
- **AMD only**, with one of three kernels that Ubuntu 24.04 gives: `7.0.0-56-generic`, `7.0.0-44-generic` or `6.17.0-42-generic`. An archive of a later build was crashed [twice on each, on virtual servers](results/kernels/README.md#the-release-0c6fcfa0f832-on-both-kernels). On other kernels `raise status` reports no protection.
- **AVIC, encrypted machines (SEV), Secure Boot and crash dump tools** must be off. virtax's installer enables AVIC.
- **I based this on virtax v0.1.19.** Six releases came after it. The newest is [v0.1.25](https://github.com/boxd-sh/virtax/releases/tag/v0.1.25) of 28 December. With my changes on v0.1.21 the machine went on in [3 of 3 crashes](https://github.com/StephenSook/as-you-were/blob/38bd164d804b261055495e23ef88cf091f51876b/results/on-0121/README.md) of a virtual server. I know of no other repair in my tree than those that [my limits](docs/LIMITS.md#faults-of-virtax-v0119-in-this-tree) name. <!-- not a result: dates of releases, and rounds that their own pages count -->
- For **`virtio-pci` and `uhci_hcd`** (old USB controllers), I trust that the second Linux's reset stopped the card.

[Full limits](docs/LIMITS.md) include [when `raise status` wrongly says yes](docs/LIMITS.md#where-raise-status-says-yes-and-should-say-no).

## Try it

```sh
git clone https://github.com/StephenSook/as-you-were.git && cd as-you-were && ./try
```

On x86-64 Linux with KVM, 9.4 GB of free memory and 11 GB of free disk. The half with my build needs an AMD processor: on Intel only the half with virtax alone runs. <!-- not a result: what ./try asks for, as docs/NUMBERS.md says --> If something is missing, `./try` shows one line that installs QEMU and adds you to the group `kvm`, and asks before it runs that line: `Shall I run it now? [Y/n]`. Until my build is published, `./try` says so and runs only the half with virtax alone. The three counts below work now. [What it does and what it needs](docs/NUMBERS.md#try-it) | [On a boxd machine](docs/NUMBERS.md#on-a-boxd-machine) | [Install on your server](docs/INSTALL.md) | [Server console](docs/pictures/README.md#console)

Without a server, count crashes again from their saved files, on any computer with Python 3.12. On my PC each of these three counts takes 3 seconds or less. First the build that I hand in and its eight crashes in a row, out of the raw files alone. It ends with `HELD`: <!-- not a result: times of one PC, and what the command counts -->

```sh
python3 tests/hundred/count.py results/rented-8/row
```

Then the 100 crashes of the rented server, out of what both counting programs and my other checks wrote down: <!-- not a result: what the command counts -->

```sh
python3 results/rented-4/count.py
```

| Look for | It means |
| --- | --- |
| `h-001 disk: whole, silent for 1900 ms` | The first crash, while another machine wrote to its disk. The machine went on, everything else that was checked was right too, and its caller heard nothing for 1,900 ms. <!-- fact: rented-4-silence-h-001 --> |
| `  silent for 1842 to 3535 ms, half of them for 2121.5 ms or less` | The caller heard nothing for 1,842 to 3,535 ms, and in half of the crashes for 2,121.5 ms or less. <!-- fact: rented-4-silent-after-100, rented-4-silent-half-after-100 --> |
| `  eight: 25 of 25 went on` | In 25 of the crashes eight machines ran at once. The one that is counted went on after each of these. <!-- fact: rented-4-eight-after-100 --> |

Then eight earlier rounds, with a [third count](tests/second-count/README.md) that reads the saved packets and answers itself. Three are with my build `59704e324c85`, two with that build and a part left out, and three with virtax alone: <!-- not a result: what the command counts -->

```sh
python3 tests/second-count/count.py --table
```

## How I built it

I made all of my own work in this repository during the hackathon, which began on 21 December 2026. Its first commit is from 23 December. The rest is other people's work, used under its own license: virtax v0.1.19 by boxd in `virtax/`, which my changes build on; three fonts under the OFL-1.1 (Anybody, Instrument Sans and Martian Mono); and lines of virtax that some of my files quote. `REUSE.toml` names each one.

I built this with AI coding agents working in parallel under my direction. Changes had to pass tests, many written to fail first, and the riskier ones also had a review by a second AI model.

## What is new

The idea is older than this project: Otherworld (2010) restarted a crashed kernel and ReHype (2011) a crashed hypervisor, each keeping what ran on it. [Earlier work](docs/DESIGN.md#earlier-work) says what each did and what I added for virtax. A US patent of Microsoft describes a recovery of this kind: ["In-place recovery of fatal system errors at virtualization hosts"](https://patents.google.com/patent/US12277040B2/en), US 12,277,040 B2, filed on 7 June 2023 and granted on 15 April 2025.

My work since 23 December 2026 includes everything outside `virtax/` except the third-party work named in [How I built it](#how-i-built-it), and my changes to the [virtax import](docs/VIRTAX-IMPORT.md). [Licences](LICENSE).
