# As You Were on virtax v0.1.21

The main branch is based on virtax v0.1.19. This branch has the same changes on v0.1.21, the release of 25 December 2026. Its source is commit `defc4b89c` of virtax, and import `38c71c1e6` has the same tree under `virtax/`, including file modes. Joined to it is the build `de53afe1b`. One repair of a test helper came after that. <!-- not a result: date of a release -->

The numbers on the front page are from builds on v0.1.19, but for one line. With the build of this branch, commit `036859a4f`, we crashed a virtual server and its machine went on, with its memory and its open connections, after 3 of 3 crashes. <!-- fact: on-0121-went-on-qemu-036859a4-b7b2ed31 --> All writes that it had confirmed before them, 115 of 115, were on the disk afterwards. <!-- fact: on-0121-confirmed-before-on-disk-qemu-036859a4-b7b2ed31 --> [`results/on-0121`](../results/on-0121/README.md) has the rounds. The real server, the cluster and the power cuts were not played with this build.

## Repairs that come with the release

We reported two of these faults ourselves.

- **[2024](https://github.com/boxd-sh/virtax/issues/2024).** An older write could land on top of a newer one that was answered already, when small writes waited for room in the pool.
- **[2057](https://github.com/boxd-sh/virtax/issues/2057).** Writes that were flushed read as zeros after the storage server alone started again, if the cluster had missed a freeze before them. The main branch has this fault still, but for a start after a crash of Linux.

Others that bear on a crash of a server:

- **[2009](https://github.com/boxd-sh/virtax/issues/2009).** After lost power a worker took copies of its own for whole that were half written.
- **[2017](https://github.com/boxd-sh/virtax/issues/2017).** A capture that was accepted while the storage server started again lacked the last writes.
- **[2052](https://github.com/boxd-sh/virtax/issues/2052).** A node stayed behind for good when its leader lost power while it sent the cluster's state.
- **[2004](https://github.com/boxd-sh/virtax/issues/2004).** A leader without a majority did not answer a change.

[v0.1.20](https://github.com/boxd-sh/virtax/releases/tag/v0.1.20) and [v0.1.21](https://github.com/boxd-sh/virtax/releases/tag/v0.1.21) list all others, such as [1944](https://github.com/boxd-sh/virtax/issues/1944), [1982](https://github.com/boxd-sh/virtax/issues/1982), [1987](https://github.com/boxd-sh/virtax/issues/1987), [1991](https://github.com/boxd-sh/virtax/issues/1991), [1992](https://github.com/boxd-sh/virtax/issues/1992), [1998](https://github.com/boxd-sh/virtax/issues/1998) and, in part, [2051](https://github.com/boxd-sh/virtax/issues/2051). We took them as they are and did not try each one with our build.

The release has no repair of 2069, 2164, 2172 and 2199, which we reported too. virtax's repairs came to its main branch later. For these faults this branch does what our main branch does. [The limits](LIMITS.md#the-whole-list) say how far that goes.

## What of ours fell away

virtax has its own repair for each of these, so ours is gone from this branch:

- **The repair of 2024** in `worker/storage/src/engine/layer.rs`. A write that another thread took into its batch is written by that thread alone, and a panic of that thread has the write fail. virtax does both in [#2035](https://github.com/boxd-sh/virtax/pull/2035). Our tests of both stay.
- **The reading of the worker's own files.** On a server that brings machines back, our worker did not start when `arriving.json` or `said-not.json` did not read. In v0.1.21 virtax's worker stops at any of its files, also where no machine is brought back. Ours still looks at the files that only we have.
- **The wider use of `Pooled`** in `worker/storage/src/engine/follow.rs`. The release shows it where we need it.

## What our tests expect here

Three of our own tests expect something else than on the main branch, because the release does something else there:

- Writes after a freeze that the cluster did not hear of are there when the storage server alone starts again (2057).
- A closed layer in which nothing was written is taken out of the disk. On the main branch it is told as whole.
- A server that keeps no disks does not open a disk while it cannot list the files of its log. It leaves them as they are and opens the disk as soon as it can.

One of virtax's own tests is red now and then, with this tree and with v0.1.21 as it was published: `a_whole_copy_an_older_build_left_keeps_what_a_checkpoint_made_safe` in `worker/storage/tests/engine/power_loss.rs`. On our test server it was red in 2 of 800 turns with this tree and in 5 of 800 with the unchanged release. While we kept the drive busy on purpose, it was red in 118 of 400 turns with each. GitHub showed it in 3 of 4 plays with this tree. The counts are in `results/older-copy-test`. We did not change it. <!-- not a result: counted from the files of results/older-copy-test -->

## What we carried

Our change touches 267 files of v0.1.19 and 270 of v0.1.21. In 235 of them the lines that we add and take away are the same on both. We fitted 31, and one has the repaired test helper. Of the three more, one is a file that virtax split off, and two hold tests that we moved. Of the 270 files, 105 are new. Paths below start in `virtax/`. <!-- not a result: counted with git diff -U0 -->

Of virtax's own 5,587 Rust tests, 5,548 stand unchanged, 39 are changed and none is gone. <!-- not a result: the test functions of the import, looked for in this tree -->

| Decision | Place | What it does |
| --- | --- | --- |
| Kept | `Cargo.lock` | The host module tests use the KVM bindings and ioctls. |
| Kept | `cli/` `src/again.rs`, `src/inside.rs`, `src/cluster.rs`, `src/machine.rs`, `tests/machine.rs`, `tests/terminal.rs`, `tests/terminal_fake/mod.rs` | Report a broken terminal call without replay. Show what a machine waits for. Check an arriving machine's live worker before silent recovery unless forced. |
| Kept | `client/` `src/route.rs`, `tests/silent.rs` | Ping an active connection so a silent peer cannot hold a call open forever. |
| Kept | `worker/bin/` `Cargo.toml`, `src/main.rs`, `src/memory.rs`, `src/real.rs`, `src/second_linux.rs`, `src/vmm.rs`, `src/waiting.rs` | Add the check that the second Linux is ready, memory and monitor access, status reporting and their dependencies. |
| Fitted | `worker/bin/src/link/dropped_tests.rs` | Test the word that a disk is another worker's. |
| Kept | `worker/bin/src/link.rs` | Use agreed ownership. Tell storage when another worker has the disk. |
| Fitted | `worker/bin/src/cluster.rs` | Keep our simulated stale view separate from the new delayed state in the cluster tests. |
| Fitted | `worker/bin/src/` `work.rs`, `work/again.rs`, `work/found.rs`, `work/known.rs`, `work/runs.rs` | Gate changes on current ownership and a known monitor. Check protection before captures. Accept the new end fields. |
| Kept | `worker/bin/src/work/` `clearing.rs`, `forgotten.rs`, `guard.rs`, `protection.rs`, `raised.rs` | Recover or restart the right machine. Hold its monitor and clear old records only when safe. |
| Kept | `worker/bin/src/work/` `alter.rs`, `disks.rs`, `durable.rs`, `left_over.rs`, `module_calls.rs`, `standing.rs`, `switch.rs`, `written.rs` | Check region owners, share dirty page reports across saves and moves, respect holds and distinguish the two ways of giving up a disk. |
| Fitted | `worker/bin/src/work/tests.rs` | Register our worker tests. |
| Fitted | `worker/bin/src/work/tests/` `elsewhere.rs`, `hibernation/store.rs`, `last.rs`, `last/restarted.rs`, `let_go.rs`, `raised.rs`, `two_workers.rs`, `two_workers/at_once.rs`, `two_workers/guest.rs`, `two_workers/late.rs`, `two_workers/still.rs` | Expect that the worker stops at a file of its own that does not read. Share the helper for moves and have an address for each test that runs beside others. |
| Kept | `worker/bin/src/work/tests/` `alter.rs`, `cleared.rs`, `giving_up.rs`, `handover.rs`, `hibernation.rs`, `hibernation/not_back.rs`, `known.rs`, `last/prepared.rs`, `last/unmarked.rs`, `machines.rs`, `names_anew.rs`, `older.rs`, `protection.rs`, `services.rs`, `standing.rs`, `stocking.rs`, `switch.rs`, `taps.rs`, `waits.rs`, `written.rs` | Test restarts, changes of owner, old views, saves and moves. |
| Kept | `worker/kernel/` `Cargo.toml`, `Kbuild`, `src/abi.rs`, `src/control.rs`, `src/failures.rs`, `src/lib.rs` | Expose the host calls for keeping and finding regions. Build the module and tests. |
| Kept | `worker/kernel/c/` `abi.h`, `crash.c`, `crash.h`, `fault.c`, `heap.c`, `inode.c`, `keep.c`, `keep.h`, `lock.c`, `main.c`, `page.c`, `step.c`, `still.c`, `still.h`, `storage.c`, `store.c`, `tables.c`, `virtax.h` | Keep pages, mappings and file references across the crash and handle concurrent faults. |
| Kept | `worker/kernel/zig/` `Away.zig`, `Chain.zig`, `Keep.zig`, `Layer.zig`, `Region.zig`, `abi.zig`, `control.zig`, `counters.zig`, `fault.zig`, `freeze.zig`, `host.zig`, `kernel.zig`, `merge.zig`, `names.zig`, `read.zig`, `storage.zig`, `tables.zig`, `write.zig`, `written.zig` | Keep region and layer ownership, page tables, dirty marks and the freeze and merge operations. |
| Kept | `worker/kernel/tests/crash/` `batch.rs`, `busy.rs`, `cases.rs`, `full.rs`, `harm.rs`, `machine.rs`, `main.rs`, `merges.rs`, `steps.rs`, `sums.rs`, `ten.rs` | Check crash boundaries and races during page and region changes. |
| Kept | `worker/kernel/tests/memory/` `away.rs`, `common.rs`, `dirty.rs`, `fault_lock.rs`, `freeze.rs`, `giving_up.rs`, `hooked`, `keeps`, `kept.rs`, `laying.rs`, `main.rs`, `mapping.rs`, `moving.rs`, `unkept` | Check page ownership, dirty tracking, mappings, freeze and release. |
| Kept | `worker/kernel/tests/costs/` `asked.rs`, `guest.rs`, `main.rs` | Measure the cost of keeping memory. |
| Kept | `worker/kernel/try/` `costs`, `costs-table`, `crash`, `gate`, `gate-module`, `in-vm`, `stock-kernel`, `stock-kernels.sha256` | Keep the module checks, supported kernel inputs and cost runs. |
| Kept | `worker/network/` `maps/src/lib.rs`, `src/netlink.rs`, `src/network.rs`, `src/tests.rs`, `src/tests/device.rs`, `src/tests/haste.rs` | Pin a closed door on a tap before the worker returns. Load programs as attached and take over the taps that are there. Make the worker's device with its hardware address. |
| Kept | `worker/storage/` `proto/virtax/storage/storage.proto`, `src/link.rs`, `src/orders.rs`, `src/wire.rs` | Say in the storage protocol that a disk is another worker's, that the worker is back, and why a disk is not served. |
| Kept | `worker/storage/` `src/alone.rs`, `src/blocks.rs`, `src/config.rs`, `src/identity.rs`, `src/lib.rs`, `src/pools.rs`, `systemd/keep.conf` | Take the store exclusively, check pools before takeover, configure keeping and signal loss of the disk to its caller. Write down which logs were found too short. |
| Fitted | `worker/storage/src/` `keep.rs`, `keep_tests.rs` | Save the actual chain. Distinguish a missed freeze from one still pending. Remove empty layers and their places together. Delay Empty behind a failed Whole. |
| Kept | `worker/storage/src/mark.rs` | Keep the number of batches the guest was told reached disk. |
| Fitted | `worker/storage/src/engine/engine.rs` | Replay from the committed chain before the worker returns. Hold a log against the number of batches that were answered, save a freeze before new writes, and record an unchain before changing the disk. A read that fails is not taken for a file that is missing. |
| Fitted | `worker/storage/src/engine/layer.rs` | Keep answer marks, write-through and permission checks on pool writes and completion. Say which checkpoint could not be read. Leave batch ownership to #2035. |
| Fitted | `worker/storage/src/engine/follow.rs` | Keep local ownership and recovery checks around following a disk. Use the release's pool reader. |
| Kept | `worker/storage/src/engine/` `cluster.rs`, `elsewhere.rs`, `let_go.rs`, `memory.rs`, `mod.rs`, `place.rs`, `pool.rs`, `room.rs`, `shared.rs`, `state.rs`, `store.rs` | Check ownership at each disk write and retry. Keep pool identities, stop and join chunk writers, wake the room keeper and carry refusal reasons. Memory and state writes use their existing permission. |
| Kept | `worker/storage/src/vhost/` `coverage.rs`, `former.rs`, `inflight.rs`, `mapped.rs`, `mod.rs`, `ordering.rs`, `queue.rs`, `request.rs`, `room.rs`, `tests.rs`, `workers.rs` | Record request order across rings, replay pending requests, retire old kick readers and signal completed work on reconnection. |
| Fitted | `worker/storage/tests/` `engine.rs`, `engine/kept.rs`, `server/durability.rs` | Check committed and unfinished freezes and short logs. Make an unconditional freeze explicit in the wire test. |
| Kept | `worker/storage/tests/` `server.rs`, `engine/elsewhere.rs`, `engine/follow.rs`, `engine/pool_reads.rs`, `engine/short_pool.rs`, `server/handover.rs`, `server/known_store.rs` | Test handover, old owners, copies, blocked writes and reads that fail. Our #2024 test holds cleaning and uses larger writes than the release's own. |
| Kept | `worker/vmm/` `build.rs`, `proto/virtax/vmm/gate.proto`, `proto/virtax/vmm/kept.proto`, `proto/virtax/vmm/saved.proto` | Define the monitor records, protection service and gate protocol. |
| Kept | `worker/vmm/src/` `assets/mod.rs`, `assets/shown.rs`, `call.rs`, `hold.rs`, `keep.rs`, `lib.rs`, `main.rs`, `storage.rs`, `orders/gate.rs` | Keep boot assets, reconnect storage, expose protection and hold strict traffic until the save is agreed. Never cut off the start of a machine's program on its way. |
| Kept | `worker/vmm/src/keep/` `access.rs`, `assets.rs`, `crash.rs`, `held.rs`, `plugged.rs`, `record.rs`, `sent.rs`, `sent_tests.rs`, `tests.rs` | Save and reopen the monitor state, pending device access, sent packets, plugged memory and crash records. Check replay. |
| Fitted | `worker/vmm/src/` `orders.rs`, `orders/tests.rs` | Keep permanent disk loss in the protection result. Ordinary stops use the new exit reason. |
| Kept | `worker/vmm/src/vm/arch/` `aarch64/clock.rs`, `aarch64/mod.rs`, `aarch64/state.rs`, `x86_64/crashed.rs`, `x86_64/legacy.rs`, `x86_64/mod.rs`, `x86_64/state.rs` | Restore x86 registers, clocks and interrupted operations. Keep the explicit arm64 limit and the architecture interfaces. |
| Fitted | `worker/vmm/src/vm/` `mod.rs`, `vcpu.rs` | Retain the guest notification on return, interrupted exit replay and read-only ranges for the new abort handling. |
| Kept | `worker/vmm/src/vm/` `away_tests.rs`, `hotplug.rs`, `memory.rs`, `mend_tests.rs`, `pci.rs`, `processors.rs`, `refused_tests.rs`, `serial.rs` | Reconnect devices, keep processor and memory state, and test failure and removal. |
| Fitted | `worker/vmm/src/vm/virtio/mem.rs` | Save the adjusted memory request and the last answer together. Test a return during a shrink. |
| Kept | `worker/vmm/src/vm/virtio/` `balloon.rs`, `held.rs`, `held_tests.rs`, `mod.rs`, `net.rs`, `ring.rs`, `ring_tests.rs`, `transport_tests.rs`, `vhost_user.rs`, `vhost_user/tests/served.rs`, `vsock/connections.rs`, `vsock/mod.rs`, `vsock/tests/begins.rs` | Rebuild queues, disk connections, network and guest sockets. Keep pending work and strict traffic ordering. |
| Kept | `worker/vmm/tests/` `kept.rs`, `kept/crash.rs`, `kept/far.rs`, `kept/halt.rs`, `kept/little.rs`, `kept/stand_in.c`, `kept/storage.rs`, `kept/tap.rs`, `kept/vmm.rs`, `kept_rounds.rs`, `strict.rs` | Exercise monitor recovery, remote and local devices, halts, tap and storage handover, and strict saves. |

## What the release changes at a crash

These are the changes from v0.1.20 to v0.1.21, grouped by the operation at risk, and what the branch does beside each. The numbers are those of virtax's pull requests. This part was read in the source.

### Monitor and memory

- **A shrink during a crash (#2040).** `worker/vmm/src/vm/virtio/mem.rs` now stops asking for more memory back after a partial shrink. Restore also raises an old request to the actual plugged amount. Both paths update the kept record through `changed`. In `vm/mod.rs`, `How::Back` already tells the guest about all devices through `configured_again`. Other restores use `take_raised`. Worker `work/alter.rs` reports the size kept.
- **A monitor that stops while starting (#2038).** `worker/vmm/src/orders.rs` fills `Busy.why_ended` on a crash or power-off. Worker `work.rs` slows repeated starts and reports the reason. Our `Ending::NotServed` still says that the machine is no longer this server's: it sets `Protection.ended`. The orders test checks the distinction.
- **Processor exits (#2037).** The arm64 monitor handles cache maintenance on read-only assets. The branch has this new path and the bus ranges as the release has them. Its x86 monitor still replays interrupted operations. On arm64 it brings no machine back, as on the main branch. The release leaves `worker/kernel/` unchanged.

### Storage and disk ownership

- **Overwritten write (#2035, issue 2024).** In `engine/layer.rs` one batch owns the write even while it waits for space. `Appending::Taken` waits for the result and `Drained` covers a panic. The branch has the release's test for small writes and our own in `tests/engine/short_pool.rs`.
- **Restart across a freeze (#2019, #2060, issue 2057).** In `engine/engine.rs` a worker view can lead the disk. `was_writing` finds where writes actually stopped. When the view lags, `made_by_freezes_here` follows local links if the worker still owns the open disk and was its last writer. Conflicting successors stop the open. `froze_here` handles evidence in the pool. Where disks are kept, the branch opens a disk by the chain that it saved, because a link can exist before the freeze succeeds. It records the successor after securing the old end and before switching the disk. On refusal the old layer takes writes again. `unheard_freeze` reports the committed live layer and top. A test of ours puts a flushed write between a committed freeze and a stray link.
- **Loss of power (#2015).** `engine/store.rs`, `layer.rs` and `engine.rs` check copies, checkpoints and log ends. Imports record the frozen end. On a server that keeps disks the branch holds the log against the number of batches that were answered, as the main branch does, and syncs the log that was read back. `durable.rs` tracks sync points for power-loss tests, including identity, memory and state files. It does not replace our count.
- **Dropping a disk (#2019, #2066, #2077).** A worker can let go of a disk it never opened, or deal with a named layer never made. A worker that wrote to the disk first pushes what is left of it. After a crash a disk that was served here can belong to another worker. So the branch keeps `is_anothers`, `OrderGiveUp.elsewhere` and the check before each write. It does not take a held or given-up disk as a sign that the old machine never ran.
- **Space and shutdown (#2028, #2026).** New room notifications wake blocked batches and retries. Serial joins wait again for outstanding threads. The branch still wakes the room keeper by itself for a stop, and the threads that write chunks are joined like the others.
- **Empty layers (#2023, #2025).** Rules 10 add conditional freeze, `Unwritten`, `Empty` and `Unchain`. A follow may be rebuilt and a pinned layer opened to verify emptiness. Where disks are kept, the branch saves the removal of the layer and its places before it changes the disk. An `Empty` report waits for a pending `Whole` to be saved. Image readiness names its layer. The wire tests and stand-ins carry the new fields.

### Worker, guest and network

- **Holds and captures (#2020, #2064, #2065).** Worker `link.rs` trusts warm and freeze answers on the current connection only. `work.rs` and `work/alter.rs` take captures in order, name the actual frozen tops and match the devices held. Copies wait for frozen layers. Hibernation waits for device changes. In the branch `may_go_on` runs after the monitor was looked up and before captures or reconciliation. The branch keeps its own checks of the owner, also on a retry.
- **Worker restart (#2014).** `work/durable.rs` saves local records across power loss. Records of a run, a machine arriving, a deletion or a leftover that do not read stop the start, and `with_runs` passes that error on. Host and guest services save their files before publishing them and can fetch older copies again. The branch keeps its own records of which machines came back.
- **Guest exit (#2006, #2010).** `guest/init` carries the exit sequence, status and acknowledgement state across handoff. When asked, init waits for the worker before powering off. An explicit stop can end that wait. Worker `inside.rs` and `work.rs` ask after Begin and on return, retry a lost conversation and handle older init. A new start clears the old exit. The records that the branch makes anew of a machine have the new field.
- **Network (#2029).** Only the two-card test and its registration changed in `worker/network`. The test reads link flags directly. The release changes no packet program and no map. The branch still closes the taps, has the worker take them over and brings the monitor's queues back.
- **Control connection (#2016, #2061).** The proposer can answer unknown after losing a majority. A stalled transfer of cluster state now times out. Neither reply says whose a machine is. Where machines are brought back, the branch ends or removes one only in a view that follows the cluster.
- **Outside the takeover (#2033, #2036, #2034, #2063).** Hold and capture tests change their waits. The installer isolates its SSH tunnel. SDKs split large byte streams, with matching nightly checks. The control and ingress fixtures follow the new messages. These changes need nothing in the branch.

## Version evidence

The import count is in `results/import.txt`. The release checksum in `tests/qemu/virtax.txt` pins the makers' build. The numbers on the front page stay with v0.1.19, but for the line that names v0.1.21. The only manifest that the release changes is the one of guest init, which gets Tokio's test utilities. Our own five lock files do not have that crate. The tests of our host module still need their two KVM crates.
