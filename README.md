# As You Were

I made a rented virtax server's own Linux panic, the one under all its machines. **The virtual machine on it kept its memory, and a caller on another server got its next answer on the same TCP connection.** A second Linux, which was waiting in that server's own memory, took over and let the machine go on.

**This is no restore from a copy.** The same machine goes on from the crash itself, on the same server, and its caller stays connected. When the whole server is lost, it does not help.

[The website](https://stephensook.github.io/as-you-were/) replays one such crash at real speed, from its recording.

**100 of 100 on the rented server.** With the release, commit `de53afe1b208` (not yet published as a package), its Linux then panicked [100 more times](results/rented-4/README.md), under four loads: idle, network traffic, disk writes, and six more machines. I ordered each panic. Before each I restarted the server and made new, small machines. In each round two programs of mine, the judges, followed one machine, the judged one. It went on every time, as both say, and all 75,860 writes that it had confirmed when the panic showed on the server's console were still on its disk. <!-- fact: rented-4-went-on-after-100, rented-4-confirmed-before-on-disk-metal-de53afe1-de53afe1 --> My [third count](results/rented-4/README.md#a-third-count-and-seven-rounds-that-it-does-not-decide) of the same rounds says so of 93 and leaves 7 undecided. <!-- not a result: second-count.txt, a count beside the judges -->
The caller heard nothing for 1,842 to 3,535 ms. [The plan](results/rented-4/before.md) was public before the first of these crashes. [What 100 of 100 can show, and what not](results/rented-4/README.md#what-100-of-100-can-show) <!-- fact: rented-4-went-on-after-100, rented-4-silent-after-100 -->

Check the first of these crashes in four clicks: [the panic](https://github.com/StephenSook/as-you-were/blob/f3acbd55de671508f9f10b955ab347f07441e259/results/rented-4/h-001/console.txt#L4), [the machine's last answer before the silence](https://github.com/StephenSook/as-you-were/blob/f3acbd55de671508f9f10b955ab347f07441e259/results/rented-4/open/h-001/guest.jsonl#L318), [its next one 1,900 ms later, with the same `boot`](https://github.com/StephenSook/as-you-were/blob/f3acbd55de671508f9f10b955ab347f07441e259/results/rented-4/open/h-001/guest.jsonl#L319) and [the verdict](https://github.com/StephenSook/as-you-were/blob/f3acbd55de671508f9f10b955ab347f07441e259/results/rented-4/again.txt#L4). <!-- fact: rented-4-silence-h-001 -->

**Another test, on virtual servers: 100 crashes in a row.** One machine went through [100 crashes](results/hundred/README.md) of two virtual servers, and virtax moved it to the other server after each. With an earlier build, `56b716047fa7`, it kept one start and the same two connections. On one of them the caller only listened. <!-- fact: hundred-held -->

**Which build.** The 100 crashes of the rented server and the Kubernetes test: the release, `de53afe1b208`. The moving picture, the comparison with virtax alone and the Postgres test on that server: `59704e324c85`, a build from before it. The 100 crashes in a row: `56b716047fa7`, also from before it. [All the others](docs/NUMBERS.md#which-build-each-one-is-from). A commit that is called a lab commit has [another id here](docs/COMMITS.md). <!-- fact: rented-4-went-on-after-100, hundred-held -->

<picture>
<source media="(max-width: 640px)" srcset="docs/pictures/moving-narrow.svg">
<img alt="Two panics of a real server's Linux, seen by a caller on another server. With virtax v0.1.19 alone the connection is lost: answer 672 is the last, the caller waits 68,465 ms, and a TCP reset comes later. With As You Were, build 59704e324c85, answer 637 comes 1,931 ms after answer 636, on the same TCP connection. The VM keeps running." src="docs/pictures/moving.svg"> <!-- not a result: read from the raw files of the two rounds by tests/pictures/moving.py -->
</picture>

The caller's clock, on the other server, measured both silences. The picture shows build `59704e324c85` of As You Were, the one before the release. Raw files: [virtax alone](results/rented-controls-2/README.md) | [As You Were](results/rented-2/README.md)

<picture>
<source media="(max-width: 640px)" srcset="docs/pictures/hundred-real-narrow.svg">
<img alt="One bar for each of the 100 crashes of the rented server, in four groups of 25 by load: idle, network traffic, disk writes, six more machines. A bar shows how long the caller heard nothing: 1,842 to 3,535 ms, half of them 2,121.5 ms or less. The machine went on after each crash." src="docs/pictures/hundred-real.svg"> <!-- fact: rented-4-went-on-after-100, rented-4-silent-after-100, rented-4-silent-half-after-100, rented-4-idle-after-100, rented-4-net-after-100, rented-4-disk-after-100, rented-4-eight-after-100 -->
</picture>

**What a panic costs today.** It ends all machines on that server. virtax starts them again from their disks, so what was only in memory is gone, such as an open transaction or a half-finished job, and their callers' connections break. With my changes, in one Postgres test, an open [transaction](results/rented-commit-1/README.md) committed after such a panic. <!-- fact: rented-commit-1-went-on -->

virtax's page on [a failed worker](https://docs.virtax.dev/setup/worker-failure) says: "Its machines can't be started on another worker, so you bring the worker back, and it starts its machines again." With my changes a second Linux waits in memory of its own on that server and takes over, and the machine is not started again. A live move can't help here: the Linux that would send the machine has crashed.

**No custom kernel.** The server keeps its Ubuntu kernel, and the second Linux starts from that same kernel file in `/boot`. My kernel code is in [virtax's own module](virtax/worker/kernel). The installer sets memory aside for the machines and for the second Linux, which takes a restart. So far machines are protected on [three kernel builds](#limits) only. <!-- not a result: what the installer does, and a limit -->

On virtual servers a small [Kubernetes](results/k3s/README.md) saw no change of a node or a pod in 3 of 3 crashes, and with virtax alone in 0 of 3. <!-- fact: k3s-kubernetes-saw-nothing-ours, k3s-kubernetes-saw-nothing-plain -->

[How it works and what was hard](#how-it-works) | [Changes to virtax](#built-on-virtax) | [Seven faults I found in it](#faults-i-found-in-virtax) | [More tests](#more-tests) | [How I tested](#how-it-was-tested) | [Cost](#on-a-day-without-a-crash) | [Limits](#limits) | [Try it](#try-it)

**Two limits to know first.** After a fatal hardware error the machines go on, and they should not: their state can be damaged. And after `vx machine back --silent` a machine can run twice. [Both, and the others](#limits)

| If you have | Look at |
| --- | --- |
| a minute | The lines at the top, and [the 100 crashes of the rented server](results/rented-4/README.md) <!-- not a result: a reading time and a link --> |
| five minutes | [How it works](#how-it-works), with [its diagram](docs/pictures/how.svg) <!-- not a result: a reading time and links --> |
| a quarter of an hour | [How I tested](#how-it-was-tested) and [the limits to know first](docs/LIMITS.md#what-to-know-first) <!-- not a result: a reading time and links --> |
| no server | [Count the 100 crashes of the rented server again](#try-it) from their saved files, on any computer with Python <!-- fact: rented-4-went-on-after-100 --> |

## On a real server

| After the panic | [virtax v0.1.19 alone](results/rented-controls-2/README.md) | [As You Were, build 59704e324c85](results/rented-2/README.md) |
| --- | --- | --- |
| Machine went on | 0 of 3 crashes. It restarted from disk | 3 of 3 crashes <!-- fact: rented-controls-2-went-on-metal-plain-59704e32, rented-2-went-on-metal-59704e32-59704e32 --> |
| The open connection | Reset | Kept, and silent for [1,931, 2,029 and 2,019 ms](docs/NUMBERS.md#what-is-in-the-two-seconds-of-silence) <!-- fact: rented-2-silence-b-1, rented-2-silence-b-2, rented-2-silence-b-3 --> |
| A new connection: from the order to crash to its first answer | 65,061 to 68,384 ms <!-- not a result: new_connection_ms of the three controls, held to their files by tests/rounds/test_readme.py --> | 2,533 to 2,535 ms <!-- fact: rented-2-new-b-3, rented-2-new-b-2 --> |
| Confirmed writes found on disk | 0 of 1,044 | 920 of 920 <!-- fact: rented-controls-2-confirmed-before-on-disk-metal-plain-59704e32, rented-2-confirmed-before-on-disk-metal-59704e32-59704e32 --> |

The controls with virtax alone ran beside this build, `59704e324c85`, the one before the release. On this server none ran beside the release.

With v0.1.24 of virtax alone, the newest release on 27 December, a machine was lost as well: in [4 of 4 judged rounds](results/github-plain-0.1.24/README.md) on GitHub's virtual servers. <!-- fact: plain-0.1.24-lost --> GitHub shows that run as red because of job 5: there the machine that was started anew fell silent later, and why is not known. <!-- fact: plain-0.1.24-silent-later -->

With [the release](results/rented-3/README.md), `de53afe1b208`, the machine went on in 3 of 3 more crashes of the rented server. <!-- fact: rented-3-went-on-metal-de53afe1-de53afe1 -->
Its caller heard nothing for 3,367, 2,036 and 1,860 ms. <!-- fact: rented-3-silence-e-1, rented-3-silence-e-2, rented-3-silence-e-3 -->
With either build, a second caller on one old connection to another machine heard nothing for 3,401 to 3,450 ms. <!-- fact: rented-3-longest-wait-third, rented-2-longest-wait-third --> [Why these differ](docs/NUMBERS.md#how-long-callers-wait)

<details>
<summary>Both crashes as a still picture, the right one to its last answer</summary>

<!-- made by tests/pictures/draw.py -->

<picture>
<source media="(max-width: 640px)" srcset="docs/pictures/contrast-narrow.svg">
<img alt="The answers of one machine to a caller on another server. With virtax alone they stop at 672 when the server's Linux panics, and the connection is reset. With As You Were they stop at 636 for 1,931 ms, go on with 637 and rise to 1,494." src="docs/pictures/contrast.svg"> <!-- fact: rented-2-silence-b-1 -->
</picture>

<!-- end of what draw.py made -->

</details>

The writes span a few seconds. By [design](https://docs.virtax.dev/internals/storage#writes-and-flushes), a virtax flush can return before the write reaches the drive. [Older writes survived](results/rented-controls-2/README.md) in a longer test. With `/keep`, As You Were waits for the drive. [What that costs](#on-a-day-without-a-crash)

In [one Postgres test on that server](results/rented-commit-1/README.md), my program sent `COMMIT` one second after the order to crash. The same process answered 1.781 s later in the same transaction. <!-- fact: rented-commit-1-waited-s, rented-commit-1-sent-after-order-s, rented-commit-1-went-on -->

<details>
<summary>Two psql sessions on virtual servers, with and without my changes</summary>

<!-- made by tests/pictures/draw.py -->

<picture>
<source media="(max-width: 640px)" srcset="docs/pictures/commit-narrow.svg">
<img alt="Two sessions of psql in which the same is typed while the Linux of the machine's server panics. With virtax v0.1.19 alone COMMIT gets no answer: the connection is lost 7.49 s after the panic, and psql says that it is not connected to a database. With As You Were COMMIT is answered 1.14 s after the panic, and the row is there, with the same transaction, 732, and the same process, 55." src="docs/pictures/commit.svg"> <!-- not a result: two sessions, read from their recordings -->
</picture>

<!-- end of what draw.py made -->

Recordings of the two sessions, [with virtax alone](results/psql-pair/plain/psql.cast) and [with As You Were](results/psql-pair/ours/psql.cast).

</details>

After a recovery the server makes itself ready for the next crash, without a restart. I tried that [on virtual servers](results/again/README.md), and with a build close to this one [on the rented server](results/rented-7/README.md), where 6 of 6 crashes in a row held. <!-- fact: rented-7-row-held --> The crashes in the table and the Postgres test ran on the build before the release, which misses [a processor that stops too late](results/late-stop/README.md). The release checks for it. [All limits](#limits)

## How it works

<!-- made by tests/pictures/draw.py -->

<picture>
<source media="(max-width: 640px)" srcset="docs/pictures/how-narrow.svg">
<img alt="A drawing in three parts: before, the panic, after. A caller has one connection to the server through all three, with a pause at the panic. The server's Linux runs virtax while a second Linux waits, then it panics and jumps, then the second Linux runs virtax. One band of memory with the machines in it goes through all three." src="docs/pictures/how.svg">
</picture>

<!-- end of what draw.py made -->

**No spare server for the recovery itself, and no copy.** The machine's memory stays where it is, in a part of the server's memory that the server's own Linux leaves alone. There is no second copy of it, and no other server has to stand by to run the machine. A live move needs the Linux under the machine to work still, and here it has crashed. [Remus](https://www.usenix.org/conference/nsdi-08/remus-high-availability-asynchronous-virtual-machine-replication) (2008) keeps a copy up to date on a second server, and that survives even the loss of the first one. But it holds back what a machine sends until the copy has caught up, so every answer waits, also on a day without a crash. Here the same machine goes on from the memory it had. So it needs the same server, with its power on. To keep the machine through the restart that comes later, you need a [second server](#limits).

**Three ways to go on.** virtax can also save a machine at one instant, a point, and start a new machine from the last one on another server.

| After the panic | The machine's memory | Its open connection | What it did since the last point |
| --- | --- | --- | --- |
| [virtax alone](results/rented-controls-2/README.md) | Gone. It went on in 0 of 3 crashes and started again from its disk <!-- fact: rented-controls-2-went-on-metal-plain-59704e32 --> | Lost | No point was made. Of the writes confirmed in the last seconds, 0 of 1,044 were on its disk <!-- fact: rented-controls-2-confirmed-before-on-disk-metal-plain-59704e32 --> |
| [The last point](results/points/README.md), one made every 10 s <!-- not a result: a setting of the test --> | As it was at the point, in a new machine, in 3 of 3 rounds <!-- fact: points-again-10s-list-went-on --> | Reset. It went on in 0 of 3 rounds <!-- fact: points-again-10s-list-connection-went-on --> | Gone: up to 505 answers that callers had, and up to 174 synced lines <!-- fact: points-again-10s-list-answers-gone, points-again-10s-list-writes-gone --> |
| [My build](results/points/README.md), without points | As it was at the panic, in 2 of 2 rounds and 1 of 1 <!-- fact: points-rounds-ours-went-on, points-again-ours-went-on --> | Went on in 2 of 2 rounds and 1 of 1 <!-- fact: points-rounds-ours-connection-went-on, points-again-ours-connection-went-on --> | Nothing gone: 0 answers and 0 lines <!-- fact: points-rounds-ours-answers-gone, points-rounds-ours-writes-gone, points-again-ours-answers-gone, points-again-ours-writes-gone --> |

The first row is from the rented server, with v0.1.19 of virtax. The other two are from virtual servers, the points with v0.1.21. In those rounds the synced lines that the new machine lacked were all still on the first machine's disk. A point also helps when the whole server is lost, and my build does not. <!-- not a result: where each row is from -->

**Processors.** KVM's copy of a register can be stale. So each processor saves its live registers while the kernel is failing, and one of them jumps into the second Linux with `kexec`. If any processor does not report that it stopped, no machine is brought back. Every panic in my tests was ordered on purpose, so I cannot say how often a real one leaves such a processor.

**Disk.** A drive can finish a write just before the panic, while the machine still waits for the answer. As You Were keeps the list of open requests. The storage server can repeat the write and publish one answer.

**Network.** The machine's TCP state stays in memory. As You Were holds back resets while it rebuilds the way to the caller.

[Code by step](docs/DESIGN.md#how-a-comeback-goes) | [One write across a panic](docs/ONE-WRITE.md) | [What can stop recovery](docs/DESIGN.md#when-linux-panics)

## Built on virtax

I use virtax's guest kernel and first program unchanged. I use `vx` to create, move and reach the machines. In this tree, [my changes](docs/HOOKS.md#what-i-changed-in-it) span 311 virtax files, 123 of them new. <!-- not a result: counted with git diff --numstat against the import -->

| Part I changed | What it does |
| --- | --- |
| Kernel module | Allocates [pages](virtax/worker/kernel/c/page.c) from kept memory and [saves processor state](virtax/worker/kernel/c/crash.c). It hooks KVM's `kvm_entry` and `kvm_exit`. |
| Monitor | [Records changes](virtax/worker/vmm/src/keep/record.rs) to each device so the [new monitor](virtax/worker/vmm/src/vm/mod.rs) can pick up where it stopped. |
| Storage | With `/keep`, [waits for the local drive](virtax/worker/storage/src/engine/store.rs) before confirming writes. The [list of open requests](virtax/worker/storage/src/vhost/inflight.rs) survives the panic. |
| Network | [`Network::tap`](virtax/worker/network/src/network.rs#L948) gives the machine its card. `Network::carry_for` carries connections during a move. After a panic [`raise-net` calls `tap` and `carry`](raise/net/src/taps.rs), the short form of `carry_for`, to restore both. |
| Worker | [Takes back running machines](virtax/worker/bin/src/work/raised.rs) without starting them again. |
| [`vx`](virtax/cli/src/machine.rs) | Asks the cluster before [`machine back --silent`](#limits). |

Of virtax's own 5,270 Rust tests, 5,225 stand unchanged in this tree. I changed 45 and removed none. In the release, `de53afe1b208`, 5,239 were unchanged and 31 changed. In the [public CI run of that release](https://github.com/StephenSook/as-you-were/actions/runs/51874273681) the `suite` jobs ran 4,975 of the 5,270 on my build, and none failed. [The other 295](tests/ci/ran.txt) did not run there: virtax itself marks 234 as ignored, most because they need its kernel module or a prepared computer, 58 were not in that build, such as those for arm64, and I left out 3 that need a quiet computer. <!-- not a result: what tests/ci/ran.py read in the logs of that run --> After you have [cloned the repository](#try-it), count virtax's tests with `python3 tests/ci/theirs.py`. <!-- not a result: what tests/ci/theirs.py prints -->

[Each call and what breaks without it](docs/VIRTAX-CALLS.md). Of [six proposed hooks](docs/HOOKS.md), I built [two as separate patches](docs/hooks) and [tried them](results/two-hooks/README.md) on one virtual server with virtax v0.1.19.

**What virtax would have to take in.** The hooks alone are not enough. What the monitor writes down of each device, and two smaller parts, [cannot become a hook](docs/HOOKS.md#what-cannot-become-a-hook) and would have to go into virtax itself. The second Linux, its installer and `raise` stay outside. My module reads private fields of KVM, so it protects machines only with a build of `kvm_amd` that it was tried with, [three so far](#limits). <!-- not a result: the list in raise/state/src/kernels.rs -->

## Faults I found in virtax

virtax's engineers confirmed all seven. I've seen them only in tests.

| Report | What went wrong | Repair in virtax |
| --- | --- | --- |
| [2024](https://github.com/boxd-sh/virtax/issues/2024) | When small writes to one disk wait for pool space, an older write can overwrite a newer confirmed one. | v0.1.21. I have my own fix. |
| [2057](https://github.com/boxd-sh/virtax/issues/2057) | If the cluster misses a disk freeze, later flushed writes can read as zeros after virtax's storage server and worker restart. | v0.1.21 |
| [2069](https://github.com/boxd-sh/virtax/issues/2069) | Both checkpoint reads fail, yet the disk opens. Most blocks read as zeros. | v0.1.22, [#2073](https://github.com/boxd-sh/virtax/pull/2073) |
| [2164](https://github.com/boxd-sh/virtax/issues/2164) | A restarting worker releases a running machine's disk if its monitor answers too late. | v0.1.22, [#2173](https://github.com/boxd-sh/virtax/pull/2173). [Disk released](results/silent-monitor-2/README.md) in 5 of 5 tests before, none of 5 after. <!-- fact: silent-monitor-before-let-go, silent-monitor-repair-let-go --> |
| [2172](https://github.com/boxd-sh/virtax/issues/2172) | After a move, restarting the old server can [reset an outbound connection](results/outbound-reset/README.md). | First step in v0.1.22, [#2182](https://github.com/boxd-sh/virtax/pull/2182). The second isn't built, so a download can still end. |
| [2199](https://github.com/boxd-sh/virtax/issues/2199) | At startup udev can overwrite the worker's network device address and cut off outside replies. | v0.1.22, [#2217](https://github.com/boxd-sh/virtax/pull/2217). [My fix](results/net/README.md#the-hardware-address-of-the-workers-device) |
| [2370](https://github.com/boxd-sh/virtax/issues/2370) | `vx machine create --wait` can wait forever when the control node it asks first isn't the leader. [Where a command did not come back](results/points/README.md). | [v0.1.23](https://github.com/boxd-sh/virtax/releases/tag/v0.1.23) |

An eighth report is new, [2842](https://github.com/boxd-sh/virtax/issues/2842) of 28 December 2026, and virtax's makers have not answered it yet. When a worker's program ends in the middle of a move, the old copy that it had paused can later run again, on a disk that is newer than the copy. I saw that in virtax's own worker tests alone, with v0.1.24 and with its main branch: each of three tests failed 5 of 5 times. My build ends the old copy in two of the three cases, [and not in the third](docs/LIMITS.md#faults-of-virtax-v0119-in-this-tree). <!-- not a result: tests of virtax itself, as the report has them -->

On servers that keep machines, my worker keeps the disk while the monitor is silent. I also [corrected report 2062](https://github.com/boxd-sh/virtax/issues/2062) because it [claimed too much](results/disk-replugged/README.md), and virtax's makers agree.

## The final test: the build that I hand in

Every other result with my changes on this page is of an earlier build. These three series play only the build that I hand in, commit [`16489dd1d84f`](docs/COMMITS.md). A series that fails or is broken off keeps its row.

| Series | Counted | Page |
|---|---|---|
| One virtual server crashes again and again for 24 hours, with no restart in between | Not over yet. It began on 28 December 2026 at 05:56 UTC <!-- not a result: when it began --> | [The plan](https://github.com/StephenSook/as-you-were/blob/b84f51e328ef16fe2ecf747c42bcbcd0ff7323c7/results/again/beacon/day-plan-3.txt), public before the first crash |
| Two rented servers of one cluster crash at the same moment, while the third stays up | **Did not pass.** In the first counted run the machines of one server went on, and those of the other were lost: [its second Linux stopped](docs/LIMITS.md#what-to-know-first). The plan ends there, so the other runs were not played | [The run](https://github.com/StephenSook/as-you-were/blob/suite/rented-cluster-plan/results/rented-cluster/README.md), [the plan](https://github.com/StephenSook/as-you-were/blob/5f855d6d95b8bab6c8a38e3296a3506e67f0c66c/results/rented-cluster/plan.txt) and [what changed in it](https://github.com/StephenSook/as-you-were/tree/d8e87b217a241d17a1bc5e8063c9ed5b1209923f/results/rented-cluster), public before the first counted crash |
| One rented server crashes again and again, with no restart in between | Not begun yet | The plan goes public before the first crash |

## More tests

**Kubernetes.** virtax plans apps such as ["managed databases, managed Kubernetes and AI sandboxes"](https://github.com/boxd-sh/virtax/blob/v0.1.21/README.md?plain=1#L245) on top of its machines. I ran a small Kubernetes (K3s) in two machines of one virtual server and crashed the server's Linux. In [3 of 3 rounds](results/k3s/README.md) the open sessions of `psql`, `redis-cli` and `curl` went on, no container was started again, and Kubernetes saw no change of a node or a pod. <!-- fact: k3s-went-on-ours, k3s-kubernetes-saw-nothing-ours -->
With virtax alone it was 0 of 3. Kubernetes got well by itself in about half a minute, but every container was started again, and what was open or in memory was gone. <!-- fact: k3s-went-on-plain, k3s-kubernetes-saw-nothing-plain -->

**A database's COMMIT.** Postgres answered COMMIT, and that answer itself crashed a virtual server's Linux. With the release, in [20 of 20 rounds](results/commit/README.md) the same connection still had the row, and so did the drive when the server started from it alone. <!-- fact: commit-ours-connection, commit-ours-drive -->
With virtax alone it was 0 of 5 for both: it confirms a write while it is still in the server's memory, as [its page on writes](https://docs.virtax.dev/internals/storage#writes-and-flushes) says. [The plan](results/commit/PLAN.md) was public before the first round that counts. <!-- fact: commit-plain-connection, commit-plain-drive -->

**Virtual cluster.** When all three nodes panicked within one second, 24 of 24 machines went on with the build `59704e324c85`. With virtax alone, 0 of 24 did. The fourth server, with shared storage, stayed up. [The controls ran on another computer](docs/TESTS.md#a-cluster-of-three). <!-- fact: three-59704e324-all-went-on, cluster-plain-old-went-on -->

**A hundred crashes in a row.** One machine went through [100 crashes of its servers](results/hundred/README.md), and virtax moved it to the other server after each. All 100 held, with one start and the same two connections. <!-- fact: hundred-held -->
It was silent for 3.057 s at the longest. Both servers were virtual, on one computer, with an earlier build, `56b716047fa7`. <!-- fact: hundred-listens-silent-s -->

<picture>
<source media="(max-width: 640px)" srcset="docs/pictures/hundred-strip-narrow.svg">
<img alt="Two bars for each of 100 crashes, one for the connection that asks and one for the one that only listens: how long no line came. The longest are at crash 2, with 2.937 s and 3.057 s. Both connections stayed open." src="docs/pictures/hundred-strip.svg"> <!-- fact: hundred-held, hundred-asks-silent-s, hundred-listens-silent-s -->
</picture>

I crashed the **rented server** four times with [eight machines at once](results/rented-traps-1/README.md). Across those runs 32 of 32 machines resumed. In the three without a planted fault, 24 of 24 also caught every hardware breakpoint. <!-- fact: rented-traps-1-went-on, rented-traps-1-whole -->
With the release, [one more such crash](results/rented-traps-2/README.md): 8 of 8 resumed and caught every one. <!-- fact: rented-traps-2-went-on, rented-traps-2-whole -->

On [GitHub's virtual servers](results/github-ours/README.md), my earlier build `9f075e0ac7ff` kept the machine and connection after 21 of 22 judged crashes. Another 11 ended without a verdict. <!-- fact: ours-public-carried-on --> <!-- fact: ours-public-not-judged -->
In the lost round the machine went on, but [the connection stopped answering](docs/TESTS.md#how-long-the-machines-and-connections-lasted) 19.7 s after the crash. I don't know why. I could have missed a later loss. <!-- fact: ours-public-lost, ours-public-lost-silent-after -->

[Test tables and controls](docs/TESTS.md) | [Builds and raw files](docs/NUMBERS.md) | [Power cuts on virtual servers](results/disk-forgets-2/README.md) | [All pictures](docs/pictures/README.md)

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

[Six other stock images](results/images/README.md) went through one crash each with my build `0c6fcfa0f832`: nginx, MySQL, memcached, Vault, Node.js and Java. 6 of 6 kept their client's connection, and those that keep something in memory still had it. With virtax alone 0 of 6 did. Node.js and Java ran a few lines of mine. <!-- fact: images-1-went-on, images-plain-1-went-on -->

[How the two tests differ](docs/NUMBERS.md#what-the-table-of-virtual-servers-leaves-out)

</details>

## How it was tested

I published the [plan](results/rented-2/before.md) before the first panic and show all eight runs: three with my build, three with virtax alone and the same three seeds, and two with a part of mine left out. One control was [started twice](results/rented-controls-2/README.md), because my own script stopped its first start before the order to crash. The machine in the table wrote each number to disk and answered a caller on another server. Two judges, one in Python and one in Go, agreed on which machines resumed. Both are programs of mine.
A [third count](results/rented-4/README.md#a-third-count-and-seven-rounds-that-it-does-not-decide), also mine and written apart from them, says of the 100 crashes that 93 went on, and leaves 7 undecided. <!-- not a result: second-count.txt, a count beside the judges -->

I left out the kept disk once and the processor record once. `raise status` warned me before both panics. The machine resumed in [0 of 2 controls](results/rented-controls-2/README.md). <!-- fact: rented-controls-2-went-on-metal-59704e32-59704e32 -->

I also planted other faults to see whether my checks notice them. [The table](docs/PLANTED.md) begins with those that they missed.

[Plan and independent count](docs/TESTS.md#how-i-counted-the-crashes) | [More tests, including a lost connection](#more-tests) | [Evidence for the main claims](CLAIMS.md)

## On a day without a crash

- **Synced writes** of 4096 bytes took **1.8 times as long** as with virtax alone. Median times were 258 and 228 microseconds against 130 microseconds. <!-- fact: rented-cost-1-write-bytes, rented-cost-1-write-ratio, rented-cost-1-write-before-us, rented-cost-1-write-after-us, rented-cost-1-write-makers-us -->
- **Slow writes.** With my build, 67 of 36,000 took over a millisecond. With virtax alone, none of 18,000 did. My longest took 43 milliseconds. <!-- fact: rented-cost-1-write-over-1-ms, rented-cost-1-write-longest-ms, rented-cost-1-write-makers-over-1-ms -->
- **A CPUID exit and return** took **1.06 times as long**. I timed only that kind of exit. <!-- fact: rented-cost-1-exit-ratio -->
- **Memory.** I reserved 13,120 MiB of 32 GiB at boot, including 10 GiB of kept memory and 2,880 MiB for the second Linux. <!-- not a result: server settings in server.txt -->

Waiting for the drive may explain the slower writes. I [didn't measure that wait separately](results/rented-cost-1/README.md).

[All of these, and replies](docs/NUMBERS.md#on-a-day-without-a-crash)

## Limits

- **After a fatal hardware error** nothing goes on, because the processor's state can be damaged then: the server starts again, and its machines from their disks. [I tried it](results/hardware-refusal/README.md) on virtual servers. The release de53afe1b208 still [goes on](results/machine-check/README.md).
- With `vx machine back --silent` just after a panic, **a machine can run twice** until its server hears from the cluster. My [`vx`](virtax/cli/src/machine.rs) refuses while the cluster calls the server alive, but goes ahead when the cluster does not answer.
- **After recovery** the server takes the old Linux's memory and loads the next second Linux. Until then `raise status` reports no protection, and a second crash ends the machines. Some servers cannot do this. `raise status` says why, and the restart that they need ends the machines still there. The release de53afe1b208 always needs that restart.
- **The caller waits.** On the real server it was 3,535 ms at the longest and 1,842 ms at the shortest, over the [100 crashes](results/rented-4/README.md) with the release. A client or a health check with a shorter time limit gives up before. <!-- fact: rented-4-silent-after-100 -->
- [**Move the machine away**](docs/INSTALL.md#after-a-crash) before restarting and bring it home afterwards. In [3 of 3 virtual runs](results/away/README.md), one machine that wrote little kept its caller's connection throughout. I have not tried it on a real server. <!-- fact: away-ours-59704e324-went-on -->
- **Hard resets and power cuts** make machines start again from disk, as with virtax alone.
- **Connections through virtax's own channel** (`vx run`, `vx ssh`) and `vx host` end.
- **Kept memory can run out.** It can be [promised to more machines than fit](docs/LIMITS.md#how-many-machines-fit-into-the-kept-memory). When it is full, a machine that needs one more page stands still, and is shown as running, until another one gives memory back.
- **A panic leaves no crash dump.** The second Linux waits in the place that a dump tool would use.

**Where I tested**

- I ordered the panics on **one real server**, a freshly started AMD EPYC 4245P with one to nine small, single-disk machines. Then two such servers of one cluster crashed at once, and [that run did not pass](#the-final-test-the-build-that-i-hand-in). The other crash tests used virtual servers. There, a machine with three disks [went through 3 of 3 crashes](results/three-disks/README.md). On one of them, [32 of 32 machines](results/dozens/README.md) went on after one crash of my build `0c6fcfa0f832`, a lab commit, silent for 7,412 ms at the longest. In a round before it, 13 of 32 stopped half a minute later: the storage pool was full. I don't know how long the silence is with dozens of machines on a real server. <!-- fact: three-disks-went-on, dozens-2-went-on, dozens-2-pause-ms, dozens-1-stopped-later -->
- **In a row, with a newer build.** On the same real server my build daaf1fff1e64, a lab commit, was ready for the next crash by itself: [6 of 6 crashes in a row](results/rented-7/README.md) with no restart in between held. With that switched off, the machine was lost on the second crash. <!-- fact: rented-7-row-held, rented-7-control-lost -->
- **What keeping a machine costs by itself,** with my build 592c7376d606, a lab commit too: the price of a synced write [is there without it](results/rented-cost-2/README.md), 1.716 times as long as with virtax alone for a machine that is not kept and 1.748 times for one that is. One CPUID exit and return takes 1.043 times as long when the machine is kept. <!-- fact: rented-cost-2-write-sync-stock, rented-cost-2-write-keep-stock, rented-cost-2-exit-keep-sync -->
- **AMD only**, with one of three kernels that Ubuntu 24.04 gives: `7.0.0-56-generic`, `7.0.0-44-generic` or `6.17.0-42-generic`. The archive of build `0c6fcfa0f832` was crashed on each of them, [twice on each, on virtual servers](results/kernels/README.md#the-release-0c6fcfa0f832-on-both-kernels). Most of my crashes were on the first, and the release `de53afe1b208` takes no other. On other kernels `raise status` reports no protection.
- **AVIC, encrypted machines (SEV), Secure Boot and crash dump tools** must be off. virtax's installer enables AVIC.
- **I based this on virtax v0.1.19.** Six releases came after it. The newest, [v0.1.25](https://github.com/boxd-sh/virtax/releases/tag/v0.1.25) of 28 December, closes 53 of the issues reported against v0.1.24 and before, by its makers' count. In [one crash with v0.1.25 alone](https://github.com/StephenSook/as-you-were/blob/355b43b9f483222e79af3ac27fbfe2ea2d7b5105/results/lab-plain-0.1.25/README.md), a control on a virtual server, the machine was lost. I know of no other repair in my tree than those that [my limits](docs/LIMITS.md#faults-of-virtax-v0119-in-this-tree) name, virtax's repair of report 2057 among them. <!-- not a result: dates of releases, and the makers' own count -->
- For **`virtio-pci` and `uhci_hcd`** (old USB controllers), I trust that the second Linux's reset stopped the card.

[Full limits](docs/LIMITS.md) include [when `raise status` wrongly says yes](docs/LIMITS.md#where-raise-status-says-yes-and-should-say-no).

## Try it

```sh
git clone https://github.com/StephenSook/as-you-were.git && cd as-you-were && ./try
```

On x86-64 Linux with KVM, 9.4 GB of free memory and 11 GB of free disk. The half with my build needs an AMD processor: on Intel only the half with virtax alone runs. <!-- not a result: what ./try asks for, as docs/NUMBERS.md says --> If something is missing, `./try` shows one line that installs QEMU and adds you to the group `kvm`, and asks before it runs that line: `Shall I run it now? [Y/n]`. Until my build is published, `./try` says so and runs only the half with virtax alone. The two counts below work now. [What it does and what it needs](docs/NUMBERS.md#try-it) | [On a boxd machine](docs/NUMBERS.md#on-a-boxd-machine) | [Install on your server](docs/INSTALL.md) | [Server console](docs/pictures/README.md#console)

Without a server, count crashes again from their saved files, on any computer with Python 3.12. First the 100 crashes of the rented server with the release, out of what both judges and my other checks wrote down: <!-- not a result: what the command counts -->

```sh
python3 results/rented-4/count.py
```

| Look for | It means |
| --- | --- |
| `h-001 disk: whole, silent for 1900 ms` | This is the first crash, while another machine wrote to its disk. The judged machine went on, and everything else that was checked was right too. Its caller heard nothing for 1,900 ms. The other crashes have such a line too. <!-- fact: rented-4-silence-h-001 --> |
| `  silent for 1842 to 3535 ms, half of them for 2121.5 ms or less` | The caller heard nothing for 1,842 to 3,535 ms, and in half of the crashes for 2,121.5 ms or less. <!-- fact: rented-4-silent-after-100, rented-4-silent-half-after-100 --> |
| `  eight: 25 of 25 went on` | In 25 of the crashes eight machines ran at once. The judged one went on after each of these. The other three loads have such a line above this one. <!-- fact: rented-4-eight-after-100 --> |

Then eight rounds from before the release, with a [third count](tests/second-count/README.md) that reads the saved packets and answers itself. Three are with my build `59704e324c85`, two with that build and a part left out, and three with virtax alone: <!-- not a result: what the command counts -->

```sh
python3 tests/second-count/count.py --table
```

## How I built it

I made all of my own work in this repository during the hackathon, which began on 21 December 2026. Its first commit is from 23 December. The rest is other people's work, used under its own license: virtax v0.1.19 by boxd in `virtax/`, which my changes build on; three fonts under the OFL-1.1 (Anybody, Instrument Sans and Martian Mono); and lines of virtax that some of my files quote. `REUSE.toml` names each one.

I built this with AI coding agents working in parallel under my direction. Changes had to pass tests, many written to fail first, and the riskier ones also had a review by a second AI model. The main crash results, such as the 100 crashes of the real server, come from plans published before their runs. <!-- fact: rented-4-went-on-after-100 -->

## What is new

A live move needs a working kernel. Going back to a saved point can undo work the machine already confirmed. As You Were keeps its memory in place and gives it a new monitor.

The idea is older than this project: Otherworld (2010) restarted a crashed kernel and ReHype (2011) a crashed hypervisor, each keeping what ran on it. [Earlier work](docs/DESIGN.md#earlier-work) says what each did and what I added for virtax.

My work since 23 December 2026 includes everything outside `virtax/` except the third-party work named in [How I built it](#how-i-built-it), and my changes to the [virtax import](docs/VIRTAX-IMPORT.md). [Licences](LICENSE).
