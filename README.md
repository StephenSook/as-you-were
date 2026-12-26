# As You Were

When the Linux of a virtax server panics, the machines on it can carry on where they were, with the same memory and the same open connections. A second Linux waits in memory of its own and takes over.

For a server that fails, [virtax's own runbook](https://docs.virtax.dev/setup/worker-failure) says: "you bring the worker back, and it starts its machines again." After a panic this spares them that start.

[How it works and what was hard](#how-it-works) | [Changes to virtax](#built-on-virtax) | [Six faults we found in it](#faults-we-found-in-virtax) | [More tests](#more-tests) | [How we tested](#how-it-was-tested) | [Cost](#on-a-day-without-a-crash) | [Limits](#limits) | [Try it](#try-it)

## On a real server

We rented a server and made its Linux panic, while a caller on another server talked to a machine on it.

| After the panic | [virtax v0.1.19 alone](results/rented-controls-2/README.md) | [As You Were, release 59704e324c85](results/rented-2/README.md) |
| --- | --- | --- |
| Machine went on | 0 of 3 crashes. It restarted from disk | 3 of 3 crashes <!-- fact: rented-controls-2-went-on-metal-plain-59704e32, rented-2-went-on-metal-59704e32-59704e32 --> |
| Caller's connection | Lost. A new one got an answer after 65 to 68 s <!-- not a result: new_connection_ms of the three controls --> | Kept, and silent for [1,931, 2,029 and 2,019 ms](docs/NUMBERS.md#what-is-in-the-two-seconds-of-silence) <!-- not a result: rented-2-silence-b-1 to b-3 --> |
| Confirmed writes found on disk | 0 of 1,044 | 920 of 920 <!-- fact: rented-controls-2-confirmed-before-on-disk-metal-plain-59704e32, rented-2-confirmed-before-on-disk-metal-59704e32-59704e32 --> |

The last row is about writes of a few seconds. In virtax, [by design](https://docs.virtax.dev/internals/storage#writes-and-flushes), a flush can return before the write reaches the drive, and [older writes survived](results/rented-controls-2/README.md) in one longer test.

After a recovery the server is not protected again until it restarts. [All limits](#limits)

<!-- made by tests/pictures/draw.py -->

<picture>
<source media="(max-width: 640px)" srcset="docs/pictures/contrast-narrow.svg">
<img alt="The answers of one machine to a caller on another server. With virtax alone they stop at 672 when the server's Linux panics, and the connection is reset. With As You Were they stop at 636 for 1,931 ms, go on with 637 and rise to 1,494." src="docs/pictures/contrast.svg"> <!-- fact: rented-2-silence-b-1 -->
</picture>

<!-- end of what draw.py made -->

## How it works

Going back to [virtax's last saved point](docs/DESIGN.md#why-not-virtaxs-saved-points) can undo work the machine has already confirmed. A live move and [Linux Live Update](https://docs.kernel.org/core-api/liveupdate.html) need a working kernel. We keep the machine's memory in place.

1. **Before the panic**, `raise` loads a second Linux into memory of its own. Neither kernel uses the machine's pages for itself. The monitor records device state as it changes.
2. **At the panic**, each processor saves what it holds of the machine. One jumps into the second Linux by `kexec`. No firmware runs.
3. **While the caller waits**, a card can still write to memory. The second Linux disables PCI bus mastering or relies on the card's reset.
4. **To resume**, it brings back storage and networking and gives the machine a new monitor over its old memory. TCP sends unanswered data again. The server's own system starts alongside the running machines.

If a server check fails or none of its machines can resume, the server restarts. If others resume, someone must stop a [refused machine](docs/RAISED.md) before it can start from disk.

**What was hard**

- The processors are inside the machines when the kernel dies. Their state has to be saved by a kernel that has just failed, and the second Linux has to know that each one has stopped.
- A device can have done its work while the machine still waits for the answer. The monitor saves the answer beside the device's new state, so the new monitor gives it back and does not do the work twice.
- A disk request can be half done. The storage server keeps the list of open requests through the panic and finishes those that are not done.
- The network has to come back without a reset. Until it does, the second Linux keeps the server silent.

[Diagram](docs/pictures/how.svg) | [Code by step](docs/DESIGN.md#how-a-comeback-goes) | [One write across a panic](docs/ONE-WRITE.md)

## Built on virtax

We use virtax's guest kernel and first program unchanged. We use `vx` to create, move and reach the machines. [Our changes](docs/HOOKS.md#what-we-changed-in-it) span 267 virtax files, 103 of them new. <!-- not a result: counted with git diff --numstat -->

| Part we changed | What it does |
| --- | --- |
| Kernel module | Allocates [pages](virtax/worker/kernel/c/page.c) from kept memory and [saves processor state](virtax/worker/kernel/c/crash.c). We hook KVM's `kvm_entry` and `kvm_exit`. |
| Monitor | [Records changes](virtax/worker/vmm/src/keep/record.rs) to each device so the [new monitor](virtax/worker/vmm/src/vm/mod.rs) can pick up where it stopped. |
| Storage | With `/keep`, [waits for the local drive](virtax/worker/storage/src/engine/store.rs) before confirming writes. The [list of open requests](virtax/worker/storage/src/vhost/inflight.rs) survives the panic. |
| Network | [`Network::tap`](virtax/worker/network/src/network.rs#L948) gives the machine its card. `Network::carry_for` carries connections during a move. After a panic [we call `tap` and `carry`](raise/net/src/taps.rs), the short form of `carry_for`, to restore both. |
| Worker | [Takes back running machines](virtax/worker/bin/src/work/raised.rs) without starting them again. |
| [`vx`](virtax/cli/src/machine.rs) | Asks the cluster before [`machine back --silent`](#limits). |

Of virtax's own 5,270 Rust tests, 5,239 stand unchanged in our tree. We changed 31 and removed none. Count them in a clone with `python3 tests/ci/theirs.py`. <!-- not a result: what tests/ci/theirs.py prints -->

[Each call and what breaks without it](docs/VIRTAX-CALLS.md). Of [six proposed hooks](docs/HOOKS.md), we built [two as separate patches](docs/hooks) and [tried them](results/two-hooks/README.md) on virtax v0.1.19.

## Faults we found in virtax

virtax's engineers confirmed all six. We've seen them only in tests.

| Report | What went wrong | Repair in virtax |
| --- | --- | --- |
| [2024](https://github.com/boxd-sh/virtax/issues/2024) | When small writes to one disk wait for pool space, an older write can overwrite a newer confirmed one. | v0.1.21. We have our own fix. |
| [2057](https://github.com/boxd-sh/virtax/issues/2057) | If the cluster misses a disk freeze, later flushed writes can read as zeros after storage restarts. | v0.1.21 |
| [2069](https://github.com/boxd-sh/virtax/issues/2069) | Both checkpoint reads fail, yet the disk opens. Most blocks read as zeros. | On main after v0.1.21, [#2073](https://github.com/boxd-sh/virtax/pull/2073) |
| [2164](https://github.com/boxd-sh/virtax/issues/2164) | A restarting worker releases a running machine's disk if its monitor answers too late. | On main after v0.1.21, [#2173](https://github.com/boxd-sh/virtax/pull/2173). [Disk released](results/silent-monitor-2/README.md) in 5 of 5 tests before, none of 5 after. <!-- fact: silent-monitor-before-let-go, silent-monitor-repair-let-go --> |
| [2172](https://github.com/boxd-sh/virtax/issues/2172) | After a move, restarting the old server can [reset an outbound connection](results/outbound-reset/README.md). | First of two fixes on main after v0.1.21, [#2182](https://github.com/boxd-sh/virtax/pull/2182) |
| [2199](https://github.com/boxd-sh/virtax/issues/2199) | At startup udev can overwrite the worker's network device address and cut off outside replies. | On main after v0.1.21, [#2217](https://github.com/boxd-sh/virtax/pull/2217). [Our fix](results/net/README.md#the-hardware-address-of-the-workers-device) |

On servers that keep machines, our worker keeps the disk while the monitor is silent. We also [corrected report 2062](https://github.com/boxd-sh/virtax/issues/2062) because it [claimed too much](results/disk-replugged/README.md).

## More tests

We crashed the **rented server** four times with [eight machines at once](results/rented-traps-1/README.md). Across those runs 32 of 32 machines resumed. Without a planted fault, 24 of 24 missed no hardware breakpoint. <!-- fact: rented-traps-1-went-on, rented-traps-1-whole -->

In [one Postgres test on that server](results/rented-commit-1/README.md), our program sent `COMMIT` one second after the order to crash. The same process answered 1.781 s later in the same transaction. <!-- fact: rented-commit-1-waited-s, rented-commit-1-sent-after-order-s, rented-commit-1-went-on -->

The same on two virtual servers, with and without our changes:

<!-- made by tests/pictures/draw.py -->

<picture>
<source media="(max-width: 640px)" srcset="docs/pictures/commit-narrow.svg">
<img alt="Two sessions of psql in which the same is typed while the Linux of the machine's server panics. With virtax v0.1.19 alone COMMIT gets no answer: the connection is lost 7.49 s after the panic, and psql says that it is not connected to a database. With As You Were COMMIT is answered 1.14 s after the panic, and the row is there, with the same transaction, 732, and the same process, 55." src="docs/pictures/commit.svg"> <!-- not a result: two sessions, read from their recordings -->
</picture>

<!-- end of what draw.py made -->

Recordings of the two sessions, [with virtax alone](results/psql-pair/plain/psql.cast) and [with As You Were](results/psql-pair/ours/psql.cast).

**Virtual cluster.** When all three nodes panicked within one second, 24 of 24 machines went on with the build `59704e324c85`. With virtax alone, 0 of 24 did. The fourth server, with shared storage, stayed up. [The controls ran on another computer](docs/TESTS.md#a-cluster-of-three). <!-- fact: three-59704e324-all-went-on, cluster-plain-old-went-on -->

**A hundred crashes in a row.** One machine went through [100 crashes of its servers](results/hundred/README.md), and virtax moved it to the other server after each. All 100 held, with one start and the same two connections. <!-- fact: hundred-held -->
It was silent for 3.057 s at the longest. Both servers were virtual, on one computer, with an earlier build, `56b716047fa7`. <!-- fact: hundred-listens-silent-s -->

<picture>
<source media="(max-width: 640px)" srcset="docs/pictures/hundred-strip-narrow.svg">
<img alt="Two bars for each of 100 crashes, one for the connection that asks and one for the one that only listens: how long no line came. The longest are at crash 2, with 2.937 s and 3.057 s. Both connections stayed open." src="docs/pictures/hundred-strip.svg"> <!-- fact: hundred-held, hundred-asks-silent-s, hundred-listens-silent-s -->
</picture>

**One lost connection.** On [GitHub's virtual servers](results/github-ours/README.md), our earlier build `9f075e0ac7ff` kept the machine and connection after 21 of 22 judged crashes. Another 11 ended without a verdict. <!-- fact: ours-public-carried-on --> <!-- fact: ours-public-not-judged -->
In the lost round the machine went on, but the connection gave its last answer 19.7 s after the crash. We don't know why. <!-- fact: ours-public-lost, ours-public-lost-silent-after -->
In the rounds that passed, the latest recorded answer came 20.8 s after the crash. We could have missed a later loss. <!-- fact: ours-public-last-answer-longest -->

An uncounted machine on the rented server [answered for ten minutes](results/rented-2/README.md) on one connection in all three runs. <!-- not a result: old.txt in results/rented-2 -->

**A processor that hangs.** Linux's own watchdog makes a panic of it after about half a minute. In two runs on virtual servers 8 of 8 machines then went on, silent for 31.6 s at the longest. <!-- fact: ways-to-die-ours-hang-went-on, ways-to-die-ours-hang-silent-s -->

[Test tables and controls](docs/TESTS.md) | [Builds and raw files](docs/NUMBERS.md) | [Power cuts on virtual servers](results/disk-forgets-2/README.md) | [All pictures](docs/pictures/README.md)

<details>
<summary>How long callers waited on the connections we recorded</summary>

<!-- made by tests/pictures/draw.py -->

<picture>
<source media="(max-width: 640px)" srcset="docs/pictures/silences-narrow.svg">
<img alt="How long nothing came over each open connection when its server's Linux panicked. With virtax alone 35 lines, 31 of 6,667 to 14,816 ms and 4 of 65,461 to 68,867 ms, each lost. With As You Were 83 lines of 1,253 to 5,554 ms, and each went on." src="docs/pictures/silences.svg"> <!-- not a result: counted from the raw files -->
</picture>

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

With our build 35828c8be2ca the open sessions of psql, redis-cli and curl went on after 3 of 3 crashes, and with virtax alone after 0 of 3. <!-- fact: stock-went-on-plain, stock-went-on-ours -->

<!-- end of what arms.py made -->

[How the two tests differ](docs/NUMBERS.md#what-the-table-of-virtual-servers-leaves-out)

</details>

## How it was tested

We published the [plan](results/rented-2/before.md) before the first panic and show all six runs. Both builds used the same three seeds. With virtax alone we ordered the panic 4 to 7 s after the caller started. The machine we judged wrote each number to disk and answered a caller on another server. <!-- fact: rented-controls-2-short-s -->

We left out the kept disk once and the processor record once. `raise status` warned us before both panics. The machine resumed in [0 of 2 controls](results/rented-controls-2/README.md). <!-- fact: rented-controls-2-went-on-metal-59704e32-59704e32 -->

**Count again** from the raw files, on [any computer](docs/NUMBERS.md#the-other-ways-to-call-try) with Git and Python:

```sh
git clone https://github.com/StephenSook/as-you-were.git && cd as-you-were && ./try check
```

For just the eight crashes in this comparison, run `python3 tests/second-count/count.py --table` in the same folder. <!-- not a result: rounds listed in tests/second-count/README.md -->

Two judges, one in Python and one in Go, agreed on which machines resumed. So did a [third count](tests/second-count/README.md), written without sight of either. It counts blocks for the whole round. The table counts writes confirmed before the panic.

[More tests, including a lost connection](#more-tests) | [Evidence for the main claims](CLAIMS.md)

## On a day without a crash

We published the [plan](results/rented-cost-1/before.md) first. On the rented server, we measured our build, virtax alone, then ours again.

- **Synced writes** of 4096 bytes took **1.8 times as long** as with virtax alone. Median times were 258 and 228 microseconds against 130 microseconds. <!-- fact: rented-cost-1-write-bytes, rented-cost-1-write-ratio, rented-cost-1-write-before-us, rented-cost-1-write-after-us, rented-cost-1-write-makers-us -->
- **Slow writes.** With our build, 67 of 36,000 took over a millisecond. With virtax alone, none of 18,000 did. Our longest took 43 milliseconds. <!-- fact: rented-cost-1-write-over-1-ms, rented-cost-1-write-longest-ms, rented-cost-1-write-makers-over-1-ms -->
- **A CPUID exit and return** took **1.06 times as long**. We timed only that kind of exit. <!-- fact: rented-cost-1-exit-ratio -->
- **Replies** took about 1 percent longer in our test. We can't rule out a slowdown of about 7 percent. <!-- not a result: rounded from results/rented-cost-1/number.txt -->
- **Memory.** We reserved 13,120 MiB of 32 GiB at boot, including 10 GiB of kept memory and 2,880 MiB for the second Linux. <!-- not a result: server settings in server.txt -->

Waiting for the drive may explain the slower writes. We [didn't measure that wait separately](results/rented-cost-1/README.md).

## Limits

- **After recovery** the server runs on the second Linux and `raise status` reports no protection until restart. A second crash or the restart ends the machines still there.
- **The caller waits about 2 s.** A client or a health check with a shorter time limit gives up before. <!-- not a result: the silences of the table above -->
- [**Move the machine away**](docs/INSTALL.md#after-a-crash) before restarting and bring it home afterwards. In [3 of 3 virtual runs](results/away/README.md), one machine that wrote little kept its caller's connection throughout. <!-- fact: away-ours-59704e324-went-on -->
- We ordered the panics on **one real server**, a freshly started AMD EPYC 4245P with one, three or eight small, single-disk machines. The other crash tests used virtual servers. There, a machine with three disks [went through 3 of 3 crashes](results/three-disks/README.md). We don't know how long the silence is with dozens of machines on one server. <!-- fact: three-disks-went-on -->
- **AMD only** with Ubuntu 24.04 kernel `7.0.0-56-generic`. On other kernels `raise status` reports no protection.
- **AVIC, encrypted machines (SEV), Secure Boot and crash dump tools** must be off. virtax's installer enables AVIC.
- **Hard resets and power cuts** make machines start again from disk, as with virtax alone.
- With `vx machine back --silent` just after a panic, **a machine can run twice** until its server hears from the cluster. Our [`vx`](virtax/cli/src/machine.rs) refuses while the cluster calls the server alive, but proceeds without an answer.
- **We based this on virtax v0.1.19.** We still have [faults fixed in v0.1.20 and v0.1.21](docs/LIMITS.md#the-whole-list), released on 24 and 25 December. <!-- not a result: dates of releases -->
- For **`virtio-pci` and `uhci_hcd`** (old USB controllers), we trust that the second Linux's reset stopped the card.
- **Connections through virtax's own channel** (`vx run`, `vx ssh`) and `vx host` end.

[Full limits](docs/LIMITS.md) include [when `raise status` wrongly says yes](docs/LIMITS.md#where-raise-status-says-yes-and-should-say-no). The real-server rounds above ran on the build before the release, which misses [a processor that stops too late](results/late-stop/README.md).

## Try it

Use x86-64 Linux with KVM. On Intel, only the test with virtax alone runs.

```sh
git clone https://github.com/StephenSook/as-you-were.git && cd as-you-were && ./try
```

`./try` talks to a machine from outside its virtual server, then makes the server's Linux panic. It runs virtax v0.1.19 first. Once we publish our build, it repeats the test and prints both results.

Allow 9.4 GB of free memory and 11 GB of disk. For virtax alone, run `./try plain` instead. It asks for 5 GB of memory and 8 GB of disk. <!-- not a result: estimates rounded up -->

`./try` asks before fixing missing requirements. `./try forget` removes the servers and lists [what stays](docs/NUMBERS.md#what-try-forget-leaves).

In a fork, enable **Actions**, choose **try**, then **Run workflow**. We haven't tested that route.

[Install on your server](docs/INSTALL.md) | [Server console](docs/pictures/README.md#console)

## What is new

Our work since 23 December 2026 includes everything outside `virtax/` and our changes to the [virtax import](docs/VIRTAX-IMPORT.md). [Licences](LICENSE).
