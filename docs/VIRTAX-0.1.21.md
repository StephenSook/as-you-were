# Crash recovery on virtax v0.1.21

The release is `defc4b89c`. Import `38c71c1e6` has the same tree under `virtax/`, including file modes. Merge `49e46034b` joins it to `7ad49ff63`. The comparison below uses the two release tags and the local tree at each step. It is a source review. The new code has yet to run on Linux.

## What we carried

The release changed 218 paths. Our difference from each release covers the same 256 paths. The added and removed lines of our patch stayed the same in 236 paths. In the other 20 we fitted the change or dropped part of it. Counts come from the Git trees and the zero-context diffs. Paths below start in `virtax/`.

| Decision | Place | What it does |
| --- | --- | --- |
| Dropped | `worker/storage/src/engine/layer.rs` | Issue 2024. Our `Queued.taken`, `answered`, drain and `append_leading` edits go. Upstream #2035 owns the queue and the wait, including the panic path. |
| Dropped | `worker/storage/src/engine/follow.rs` | Upstream exposes `Pooled` and `Pooled::new` at the scope that replay needs. We no longer change their visibility. |
| Kept | `Cargo.lock` | The host module tests use the KVM bindings and ioctls. |
| Kept | `cli/` `src/again.rs`, `src/inside.rs`, `src/cluster.rs`, `src/machine.rs`, `tests/machine.rs`, `tests/terminal.rs`, `tests/terminal_fake/mod.rs` | Report a broken terminal call without replay. Show what a machine waits for. Check an arriving machine's live worker before silent recovery unless forced. |
| Kept | `client/` `src/route.rs`, `tests/silent.rs` | Ping an active connection so a silent peer cannot hold a call open forever. |
| Kept | `worker/bin/` `Cargo.toml`, `src/main.rs`, `src/memory.rs`, `src/real.rs`, `src/second_linux.rs`, `src/vmm.rs`, `src/waiting.rs` | Keep the second Linux readiness check, memory and monitor access, status reporting and their dependencies. |
| Kept | `worker/bin/src/` `link.rs`, `link/dropped_tests.rs` | Use agreed ownership. Tell storage when another worker has the disk. |
| Fitted | `worker/bin/src/cluster.rs` | Keep our simulated stale view separate from the new delayed state in the cluster tests. |
| Fitted | `worker/bin/src/` `work.rs`, `work/known.rs`, `work/found.rs` | Gate changes on current ownership and a known monitor. Check protection before captures. Accept the new end fields. |
| Kept | `worker/bin/src/work/` `again.rs`, `clearing.rs`, `forgotten.rs`, `guard.rs`, `protection.rs`, `raised.rs` | Recover or restart the right machine. Hold its monitor and clear old records only when safe. |
| Kept | `worker/bin/src/work/` `alter.rs`, `disks.rs`, `left_over.rs`, `module_calls.rs`, `standing.rs`, `switch.rs`, `written.rs` | Check region owners, share dirty page reports across saves and moves, respect holds and distinguish the two ways of giving up a disk. |
| Kept | `worker/bin/src/work/tests.rs` | Register the local worker tests. |
| Fitted | `worker/bin/src/work/tests/` `raised.rs`, `two_workers.rs`, `two_workers/at_once.rs`, `two_workers/late.rs` | Handle failures loading run records. Share the move helper and separate loopback addresses for concurrent tests. |
| Kept | `worker/bin/src/work/tests/` `alter.rs`, `cleared.rs`, `elsewhere.rs`, `giving_up.rs`, `handover.rs`, `hibernation.rs`, `hibernation/not_back.rs`, `known.rs`, `last.rs`, `last/prepared.rs`, `last/unmarked.rs`, `let_go.rs`, `machines.rs`, `names_anew.rs`, `older.rs`, `protection.rs`, `services.rs`, `standing.rs`, `stocking.rs`, `switch.rs`, `taps.rs`, `two_workers/guest.rs`, `two_workers/still.rs`, `waits.rs`, `written.rs` | Exercise restarts, ownership changes, stale views, saves and handovers. Keep the existing timing repairs shared with the unchanged comparison tree. |
| Kept | `worker/kernel/` `Cargo.toml`, `Kbuild`, `src/abi.rs`, `src/control.rs`, `src/failures.rs`, `src/lib.rs` | Expose the host calls for keeping and finding regions. Build the module and tests. |
| Kept | `worker/kernel/c/` `abi.h`, `crash.c`, `crash.h`, `fault.c`, `heap.c`, `inode.c`, `keep.c`, `keep.h`, `lock.c`, `main.c`, `page.c`, `step.c`, `still.c`, `still.h`, `storage.c`, `store.c`, `tables.c`, `virtax.h` | Keep pages, mappings and file references across the crash and handle concurrent faults. |
| Kept | `worker/kernel/zig/` `Away.zig`, `Chain.zig`, `Keep.zig`, `Layer.zig`, `Region.zig`, `abi.zig`, `control.zig`, `counters.zig`, `fault.zig`, `freeze.zig`, `host.zig`, `kernel.zig`, `merge.zig`, `names.zig`, `read.zig`, `storage.zig`, `tables.zig`, `write.zig`, `written.zig` | Keep region and layer ownership, page tables, dirty marks and the freeze and merge operations. |
| Kept | `worker/kernel/tests/crash/` `batch.rs`, `busy.rs`, `cases.rs`, `full.rs`, `harm.rs`, `machine.rs`, `main.rs`, `merges.rs`, `steps.rs`, `sums.rs`, `ten.rs` | Check crash boundaries and races during page and region changes. |
| Kept | `worker/kernel/tests/memory/` `away.rs`, `common.rs`, `dirty.rs`, `fault_lock.rs`, `freeze.rs`, `giving_up.rs`, `hooked`, `keeps`, `kept.rs`, `laying.rs`, `main.rs`, `mapping.rs`, `moving.rs`, `unkept` | Check page ownership, dirty tracking, mappings, freeze and release. |
| Kept | `worker/kernel/tests/costs/` `asked.rs`, `guest.rs`, `main.rs` | Measure the cost of keeping memory. |
| Kept | `worker/kernel/try/` `costs`, `costs-table`, `crash`, `gate`, `gate-module`, `in-vm`, `stock-kernel`, `stock-kernels.sha256` | Keep the module checks, supported kernel inputs and cost runs. |
| Kept | `worker/network/` `maps/src/lib.rs`, `src/network.rs`, `src/tests.rs`, `src/tests/haste.rs` | Pin a closed door on a tap before the worker returns. Load programs as attached and take over the existing taps. Keep the tests. |
| Kept | `worker/storage/` `proto/virtax/storage/storage.proto`, `src/link.rs`, `src/orders.rs`, `src/wire.rs` | Carry the explicit elsewhere flag on give-up and the worker's return through the storage protocol. |
| Kept | `worker/storage/` `src/alone.rs`, `src/blocks.rs`, `src/config.rs`, `src/lib.rs`, `src/pools.rs`, `systemd/keep.conf` | Take the store exclusively, check pools before takeover, configure keeping and signal loss of the disk to its caller. |
| Fitted | `worker/storage/src/` `keep.rs`, `keep_tests.rs` | Save the actual chain. Distinguish a missed freeze from one still pending. Remove empty layers and their places together. Delay Empty behind a failed Whole. |
| Kept | `worker/storage/src/mark.rs` | Keep the number of batches the guest was told reached disk. |
| Fitted | `worker/storage/src/engine/engine.rs` | Replay from the committed chain before the worker returns. Guard local and frozen ends, save a freeze before new writes, and record an unchain before changing the disk. |
| Fitted | `worker/storage/src/engine/layer.rs` | Keep answer marks, write-through and permission checks on pool writes and completion. Leave batch ownership to #2035. |
| Fitted | `worker/storage/src/engine/follow.rs` | Keep local ownership and recovery checks around following a disk. Use the release's pool reader. |
| Kept | `worker/storage/src/engine/` `elsewhere.rs`, `let_go.rs`, `memory.rs`, `mod.rs`, `place.rs`, `pool.rs`, `room.rs`, `shared.rs`, `state.rs`, `store.rs` | Check ownership at each disk write and retry. Keep pool identities, stop and join chunk writers, wake the room keeper and carry refusal reasons. Memory and state writes use their existing permission. |
| Kept | `worker/storage/src/vhost/` `coverage.rs`, `former.rs`, `inflight.rs`, `mapped.rs`, `mod.rs`, `ordering.rs`, `queue.rs`, `request.rs`, `room.rs`, `tests.rs`, `workers.rs` | Record request order across rings, replay pending requests, retire old kick readers and signal completed work on reconnection. |
| Fitted | `worker/storage/tests/` `engine/kept.rs`, `server/durability.rs` | Check committed and unfinished freezes and short logs. Make an unconditional freeze explicit in the wire test. |
| Kept | `worker/storage/tests/` `engine.rs`, `server.rs`, `engine/elsewhere.rs`, `engine/follow.rs`, `engine/short_pool.rs`, `server/handover.rs` | Cover handover, old owners, copies and blocked writes. Our #2024 test holds cleaning and uses larger writes than the new test. |
| Kept | `worker/vmm/` `build.rs`, `proto/virtax/vmm/gate.proto`, `proto/virtax/vmm/kept.proto`, `proto/virtax/vmm/saved.proto` | Define the monitor records, protection service and gate protocol. |
| Kept | `worker/vmm/src/` `assets/mod.rs`, `assets/shown.rs`, `hold.rs`, `keep.rs`, `lib.rs`, `main.rs`, `storage.rs`, `orders/gate.rs` | Keep boot assets, reconnect storage, expose protection and hold strict traffic until the save is agreed. |
| Kept | `worker/vmm/src/keep/` `access.rs`, `assets.rs`, `crash.rs`, `held.rs`, `plugged.rs`, `record.rs`, `sent.rs`, `sent_tests.rs`, `tests.rs` | Save and reopen the monitor state, pending device access, sent packets, plugged memory and crash records. Check replay. |
| Fitted | `worker/vmm/src/` `orders.rs`, `orders/tests.rs` | Keep permanent disk loss in the protection result. Ordinary stops use the new exit reason. |
| Kept | `worker/vmm/src/vm/arch/` `aarch64/clock.rs`, `aarch64/mod.rs`, `aarch64/state.rs`, `x86_64/crashed.rs`, `x86_64/legacy.rs`, `x86_64/mod.rs`, `x86_64/state.rs` | Restore x86 registers, clocks and interrupted operations. Keep the explicit arm64 limit and the architecture interfaces. |
| Fitted | `worker/vmm/src/vm/` `mod.rs`, `vcpu.rs` | Retain the guest notification on return, interrupted exit replay and read-only ranges for the new abort handling. |
| Kept | `worker/vmm/src/vm/` `away_tests.rs`, `hotplug.rs`, `memory.rs`, `mend_tests.rs`, `pci.rs`, `processors.rs`, `refused_tests.rs`, `serial.rs` | Reconnect devices, keep processor and memory state, and test failure and removal. |
| Fitted | `worker/vmm/src/vm/virtio/mem.rs` | Save the adjusted memory request and the last answer together. Test a return during a shrink. |
| Kept | `worker/vmm/src/vm/virtio/` `balloon.rs`, `held.rs`, `held_tests.rs`, `mod.rs`, `net.rs`, `transport_tests.rs`, `vhost_user.rs`, `vhost_user/tests/served.rs`, `vsock/connections.rs`, `vsock/mod.rs` | Rebuild queues, disk connections, network and guest sockets. Keep pending work and strict traffic ordering. |
| Kept | `worker/vmm/tests/` `kept.rs`, `kept/crash.rs`, `kept/far.rs`, `kept/halt.rs`, `kept/little.rs`, `kept/stand_in.c`, `kept/storage.rs`, `kept/tap.rs`, `kept/vmm.rs`, `kept_rounds.rs`, `strict.rs` | Exercise monitor recovery, remote and local devices, halts, tap and storage handover, and strict saves. |

## What the release changes at a crash

These are the changes from `up-0.1.20` through `up-0.1.21`, grouped by the operation at risk. The numbers identify upstream changes. They include tests and protocol updates.

### Monitor and memory

- **A shrink during a crash (#2040).** `worker/vmm/src/vm/virtio/mem.rs` now stops asking for more memory back after a partial shrink. Restore also raises an old request to the actual plugged amount. Both paths update the kept record through `changed`. In `vm/mod.rs`, `How::Back` already tells the guest about all devices through `configured_again`. Other restores use `take_raised`. Worker `work/alter.rs` reports the size kept.
- **A monitor that stops while starting (#2038).** `worker/vmm/src/orders.rs` fills `Busy.why_ended` on a crash or power-off. Worker `work.rs` slows repeated starts and reports the reason. `Ending::NotServed` must still end local ownership. It sets `Protection.ended`. The orders test checks the distinction.
- **Processor exits (#2037).** The arm64 monitor handles cache maintenance on read-only assets. Keep the new abort path and the bus ranges, including an empty range list in the local fixture. The x86 monitor still replays interrupted operations. There is no new arm64 live recovery path. The release leaves `worker/kernel/` unchanged.

### Storage and disk ownership

- **Overwritten write (#2035, issue 2024).** In `engine/layer.rs` one batch owns the write even while it waits for space. `Appending::Taken` waits for the result and `Drained` covers a panic. Both the release test for small writes and the local test in `tests/engine/short_pool.rs` remain.
- **Restart across a freeze (#2019, #2060, issue 2057).** In `engine/engine.rs` a worker view can lead the disk. `was_writing` finds where writes actually stopped. When the view lags, `made_by_freezes_here` follows local links if the worker still owns the open disk and was its last writer. Conflicting successors stop the open. `froze_here` handles evidence in the pool. A kept open uses the saved chain. A link can exist before the freeze succeeds. We record the successor after securing the old end and before switching the disk. On refusal the old layer takes writes again. `unheard_freeze` reports the committed live layer and top. The new kept test puts a flushed write between a committed freeze and a stray link.
- **Loss of power (#2015).** `engine/store.rs`, `layer.rs` and `engine.rs` check copies, checkpoints and log ends. Imports record the frozen end. Kept replay checks the answer marks first and syncs the recovered log. Where there are no marks, it refuses a log with two ends and a frozen layer short of its recorded end, until a person makes the file `own-end`. A short frozen layer is never told whole, as in the release. `durable.rs` tracks sync points for power-loss tests, including identity, memory and state files. It does not replace the kept marks.
- **Dropping a disk (#2019, #2066, #2077).** A worker can let go of a disk it never opened, or deal with a named layer never made. A local writer must first push its own outstanding data. A disk already served here before the crash can now belong elsewhere. Keep `is_anothers`, `OrderGiveUp.elsewhere` and the per-write checks. A held or given-up disk alone still cannot prove that the old guest never ran.
- **Space and shutdown (#2028, #2026).** New room notifications wake blocked batches and retries. Serial joins wait again for outstanding threads. Keep the separate stop wake for the room keeper and include the local chunk writers in the join. The image worker change describes the new join behavior.
- **Empty layers (#2023, #2025).** Rules 10 add conditional freeze, `Unwritten`, `Empty` and `Unchain`. A follow may be rebuilt and a pinned layer opened to verify emptiness. Save removal of the layer and its places before changing the disk. An `Empty` report waits for a pending `Whole` to be saved. Image readiness names its layer. The wire tests and stand-ins carry the new fields.

### Worker, guest and network

- **Holds and captures (#2020, #2064, #2065).** Worker `link.rs` trusts warm and freeze answers on the current connection only. `work.rs` and `work/alter.rs` take captures in order, name the actual frozen tops and match the devices held. Copies wait for frozen layers. Hibernation waits for device changes. The local `may_go_on` check runs after the monitor lookup and before captures or reconciliation. Keep the local owner checks even on a retry.
- **Worker restart (#2014).** `work/durable.rs` saves local records across power loss. Unreadable records of a run, a machine arriving, a deletion or a leftover can stop startup. Propagate that failure from `with_runs`. Host and guest services save their files before publishing them and can fetch older copies again. Keep our separate records of which machines came back.
- **Guest exit (#2006, #2010).** `guest/init` carries the exit sequence, status and acknowledgement state across handoff. When asked, init waits for the worker before powering off. An explicit stop can end that wait. Worker `inside.rs` and `work.rs` ask after Begin and on return, retry a lost conversation and handle older init. A new start clears the old exit. Local reconstructed machine records initialize the new field.
- **Network (#2029).** Only the two-card test and its registration changed in `worker/network`. The test reads link flags directly. No packet program or map changed upstream. Keep closed taps, the worker takeover and monitor queue recovery.
- **Control connection (#2016, #2061).** The proposer can answer unknown after losing a majority. A stalled transfer of cluster state now times out. Neither reply proves ownership. Keep the requirement for an agreed view before destructive work.
- **Outside the takeover (#2033, #2036, #2034, #2063).** Hold and capture tests change their waits. The installer isolates its SSH tunnel. SDKs split large byte streams, with matching nightly checks. The control and ingress fixtures follow the new messages. These changes need no local replay code.

## Version evidence

The import count is in `results/import.txt`. The release checksum in `tests/qemu/virtax.txt` pins the makers' build. It leaves the measured rounds on v0.1.19. The only upstream manifest change enables Tokio test utilities for guest init. Upstream keeps its lock. The five outside locks do not include that guest crate. The local host module still needs its two KVM test dependencies.
