# What this uses and changes in virtax

In work. One line per virtax function that is called or changed on the path of a crash: file, line, and what breaks without it.

- `virtax/worker/kernel/c/main.c`, start and end of the module: call `virtax_still_start` and `virtax_still_end`. Without them the crash path writes down nothing and the server counts as not protected.
- `virtax/worker/kernel/c/main.c`, start and end of the module: call `virtax_crash_start` and `virtax_crash_end` (`c/crash.c`). Without them the machines' processors, interrupt controllers and clocks die with the server's Linux.
- `virtax/worker/kernel/c/page.c`, `virtax_page_new` and `virtax_page_put`: every page of a machine comes from the kept region and goes back to it. Without this a second Linux finds no machine's memory.
- `virtax/worker/kernel/c/store.c`, `virtax_store_offer`, `_lay`, `_set`, `_unzero`, `_take` and `_free`: a page gets its note before it can be found in its layer, and loses it when no layer has it. Without this a page is there and its place is not known.
- `virtax/worker/kernel/zig/Region.zig`, `create` and `destroy`, `zig/freeze.zig`, `region`, `zig/control.zig`, `importLayer`, `receiveLayer` and `mapRegion`, `zig/storage.zig`, `virtax_storage_finish`, and `zig/Layer.zig`, `unlist`: each writes the change into the kept region's tables before it counts. Without this a second Linux finds pages and does not know whose they are.
- `virtax/worker/kernel/c/main.c`, `virtax_host_init`: a second Linux makes layers, regions and memories again from the tables and the notes before the module's devices are there (`zig/Keep.zig`, `virtax_keep_find`). A region comes back under the name, size, own layer, memory and place in it that it had, and a name given before the crash is never given to another region. One that does not come back is listed as refused, with the reason; it has no name there only where its own table entry is damaged. Until it has found all and the module's devices and thread are there, it only reads the tables and the notes (`virtax_keep_leave` in `c/keep.h`, `virtax_keep_take_over` in `c/main.c`): where that Linux crashes on the way, has too little memory or cannot start the module, the next one finds the same. While the notes count alone, a checksum over them is in the region's head (`settled`), so that one lost in that time is not taken for a free page. virtax's worker compares what the module lists with what it remembers (`virtax/worker/bin/src/work.rs`, `take_up`). Shown by: `worker/kernel/try/crash 7.0.0-56-generic names note-gone struct-page-gone layer-damaged region-damaged layer-of-a-file`, `note-gone-once-settled note-moved-once-settled` for a note lost in that time, `steps@250^all struct-page-lost-and-crashed-again^all` for a second crash at each step of finding them, `memory-fails steps-without-memory@250` for each request for memory that fails there, and `start-fails steps-without-start@250` for each step of the module's start that fails after it.
- `virtax/worker/kernel/zig/merge.zig`, `region`, and `zig/Layer.zig`, `put`: a merged layer's entry names the layers that its pages have in their notes, and such a layer keeps its number after it is forgotten, until no merged layer names it. When these would be more than 32, the pages that only the merged layer has get its own number first (`zig/Layer.zig`, `own`). Without this the pages of a merged layer belong to no layer, or to another one that got the number. Shown by: `worker/kernel/try/crash 7.0.0-56-generic steps@NUMBER`, a crash at each step from a layer's making to its end, and `merges@renamed:NUMBER`, at a page that gets another number.
- `virtax/worker/kernel/zig/write.zig`, `pages`: zeros laid over a page of a layer below are a page of their own, since the shared page of zeros has no note.
- `virtax/worker/kernel/c/fault.c`, `virtax_answer`: a page fault that finds the region full fails (SIGBUS). virtax's own answer would let the fault come again without end.
- `virtax/worker/kernel/zig/control.zig`, `createRegion` and `putAway`: a machine larger than what is free is refused with both numbers, and putting pages away is not permitted.
- The controls use `virtax/cli/src/storage.rs:637,382` for the boot disk and network, `machine.rs:505,619,859,809` to create, inspect, stop and start the same guest, and `ports.rs:140` for a direct TCP connection.
- Cleanup checks the label and ID before it releases a port or removes a machine, network or disk. See `virtax/cli/src/ports.rs:189,273`, `machine.rs:686,748` and `storage.rs:397,412,707,722`.
- With the prepared guest disk, `virtax/cli/src/storage.rs:653` copies it before the witness writes its marker.
- The outside caller listens with `vx machine console`, `virtax/cli/src/machine.rs:1242`. Without it the round only knows what the guest says that it printed. The line has to hold the number that was just asked for.
- The number of processors that the machine was made with is `shape.cpus` of `vx machine get`, `virtax/cli/src/machine.rs:619`. Without it a guest that lost a processor could leave it out of its answers.
- The disposable PostgreSQL machine uses the image environment option in `virtax/cli/src/words.rs:134-136`. The Redis machine passes its memory-only settings as command arguments in `virtax/cli/src/machine.rs:453-473`.
- The file test transfers a static binary over `vx machine exec --input` (`virtax/cli/src/inside.rs:130-154,221-228`). Its hash is checked in the guest before each execution.

In the storage server all of it is on only where `VIRTAX_KEEP_STORAGE` names a folder. Without one, writes, the order of requests and the request tables are as in virtax.

- `storage/src/engine/store.rs` writes live batches through in `LayerStore::write_local`; `write_chunk` still buffers fetched data.
- `storage/src/engine/layer.rs` starts a spare segment in `Layer::new` and releases it in `seal`.

- `storage/src/vhost/queue.rs` submits reads and changes through one `room::Gate` per disk. A span stays busy through `add_used`. Flush, discard and write zeroes fence all spans.

- `storage/src/vhost/inflight.rs` creates and checks the kept inode. `Device::set_vring_enable` in `vhost/mod.rs` rejects an uncovered queue.

- `storage/src/keep.rs` stands between the engine and the worker (`engine::Cluster`): it keeps each answer about an open disk before the engine uses it. `lib.rs` `serve` puts it there. `Engine` calls it in `warm_as_once`, `take_over_once`, `freeze`, `grow`, `release` and `resume`, and in `drop_volume_for`, `give_up_volume` and `let_go_removed` before a disk leaves what it has open. Without it a disk waits for a worker after a crash.

- `storage/src/vhost/queue.rs` `run` asks `Gate::takes_new` before it takes a request. Without it a ring could read a change that another ring left open, answer it, and lose what came after when the change is done again.
- `worker/vmm/src/vm/vcpu.rs`, `run`: every access of a processor to a device goes through `Buses::access`, which numbers it. Without the number a new monitor cannot tell an access that was made from one that was not.
- `worker/vmm/src/vm/pci.rs` (`Root`), `serial.rs` (`Port`), `hotplug.rs`, `processors.rs`, `virtio/mem.rs` (`Plugged`), `arch/x86_64/legacy.rs` (`Clock`), `virtio/vsock/connections.rs`: each writes its state down where it changes, under its own lock. Without one of them its device comes back as it was at the start.
- `worker/vmm/src/vm/mod.rs`, `Prepared::restore`: a machine that comes back is not told, its processors' open accesses are carried out before one of them runs, each queue is called once, and a disk whose storage server is missing does not stop it.
- `worker/vmm/src/vm/arch/x86_64/state.rs`, `restore_processor`, `processor_as` and `restore_chips`: after a crash the machine's time counter goes on from the crash (`crashed.rs`, field `crashed_at` of the state) and does not start again where it stood. Without it the machine's date is behind by the pause.
- `worker/vmm/src/vm/virtio/vhost_user.rs`, `VhostUserBlock::start`: the table of a kept machine's disk goes to the storage server with an answer asked for, before any queue. Without the answer a refusal would only be in the storage server's log, and requests could be made twice.
- `worker/vmm/src/vm/vcpu.rs`, `run`: every access of a processor to a device goes through `Buses::access`, which numbers it. Without the number a new monitor cannot tell an access that was made from one that was not.
- `worker/vmm/src/vm/pci.rs` (`Root`), `serial.rs` (`Port`), `hotplug.rs`, `processors.rs`, `virtio/mem.rs` (`Plugged`), `arch/x86_64/legacy.rs` (`Clock`), `virtio/vsock/connections.rs`: each writes its state down where it changes, under its own lock. Without one of them its device comes back as it was at the start.
- `worker/vmm/src/vm/mod.rs`, `Prepared::restore`: a machine that comes back is not told, its processors' open accesses are carried out before one of them runs, each queue is called once, and a disk whose storage server is missing does not stop it.
- `worker/vmm/src/vm/virtio/vhost_user.rs`, `VhostUserBlock::start`: the table of a kept machine's disk goes to the storage server with an answer asked for, before any queue. Without the answer a refusal would only be in the storage server's log, and requests could be made twice. The table is asked for in `VhostUserBlock::keep`, before the machine runs, and again in `before_start` or `before_repair` after a reset: the record has it before `activate` runs.
- `worker/vmm/src/storage.rs`, `Storage::attach`: the refusal `virtax.storage.NotServed` is told apart from the ones that are tried again. `Joins::ends` in `worker/vmm/src/vm/mod.rs` ends a machine that came back on that word. virtax lets a machine run on without a disk that another server has (`worker/bin/src/work.rs`, `runs_elsewhere_by_mistake`), and any machine that did not come back still does. Without it a machine could run on two servers.
- `worker/vmm/src/orders.rs`: the machine's order is written at its start and at each disk, card and size that is added or taken away.
- `worker/vmm/src/vm/mod.rs`, `Built::finish`: the machine's processors are given to the host module's `/dev/virtax-crash` before the first of them runs. Without it nothing of them is left after a crash of the server's Linux.
- `storage/src/engine/store.rs` writes live batches through in `LayerStore::write_local`; `write_chunk` still buffers fetched data.
- `storage/src/engine/layer.rs` starts a spare segment in `Layer::new` and releases it in `seal`.

- `storage/src/vhost/queue.rs` submits reads and changes through one `room::Gate` per disk. A span stays busy through `add_used`. Flush, discard and write zeroes fence all spans.

- `storage/src/vhost/inflight.rs` creates and checks the kept inode. `Device::set_vring_enable` in `vhost/mod.rs` rejects an uncovered queue.
- `virtax/worker/kernel/zig/control.zig`, `createRegion` and `putAway`: a machine larger than what is free is refused with both numbers, and putting pages away is not permitted.
- `worker/vmm/src/vm/vcpu.rs`, `Processors::ask_to_write_down`: they are offered again while the machine runs, and `Gate` holds one processor back for each call. Without it a module that comes after the machine would never have it.
- `/dev/virtax-control`, request 17 (`keep_status` in `virtax/worker/kernel/zig/Keep.zig`), and `/sys/module/virtax_host/parameters/keep_state`: the second Linux loads the module with the `keep_at`, `keep_size` and `keep_room` of the one that ran, and these say whether it found what that one kept. Without them no machine goes on.
- The controls use `virtax/cli/src/storage.rs:637,382` for the boot disk and network, `machine.rs:505,619,859,809` to create, inspect, stop and start the same guest, and `ports.rs:140` for a direct TCP connection.
- Cleanup checks the label and ID before it releases a port or removes a machine, network or disk. See `virtax/cli/src/ports.rs:189,273`, `machine.rs:686,748` and `storage.rs:397,412,707,722`.
- With the prepared guest disk, `virtax/cli/src/storage.rs:653` copies it before the witness writes its marker.
- The outside caller listens with `vx machine console`, `virtax/cli/src/machine.rs:1242`. Without it the round only knows what the guest says that it printed. The line has to hold the number that was just asked for.
- The number of processors that the machine was made with is `shape.cpus` of `vx machine get`, `virtax/cli/src/machine.rs:619`. Without it a guest that lost a processor could leave it out of its answers.
- The disposable PostgreSQL machine uses the image environment option in `virtax/cli/src/words.rs:134-136`. The Redis machine passes its memory-only settings as command arguments in `virtax/cli/src/machine.rs:453-473`.
- The file test transfers a static binary over `vx machine exec --input` (`virtax/cli/src/inside.rs:130-154,221-228`). Its hash is checked in the guest before each execution.
- `worker/bin/src/work.rs`, `pass`: calls `take_back` before it hands out work and before the worker answers whether it runs a machine, and hands out none for a machine that is left alone. Without it a machine that did not come back is started from its disks at once.
- `worker/bin/src/work.rs`, `start_now`: reads the machine's file and its label once more, at the start and again when the disks are open and the worker's view of the cluster follows. Without it any other way to a start would pass it by.
- `worker/bin/src/work.rs`, `take_in`: a monitor that waits for its machine's state is not ended, and one that was started for a machine is not taken as a spare one, while the machine has its file. Without it a worker that starts too early ends the machine that is about to come back.
- `worker/bin/src/work.rs`, `in_use`: the disks of a machine that is left alone stay held here. Without it they are let go as idle.
- `worker/bin/src/cluster.rs`, `Cluster::kept_strictly`, and `worker/bin/src/real.rs`: the worker reads a machine's label `recovery` from the cluster's record. Without it a machine that is to stand still is started from its disks after a reset.
- `worker/bin/src/waiting.rs`, `Source::Again`: the text a machine shows while it runs again without what it had. Without it a comeback and a start look the same.
- `control/bin/src/channels.rs`, `Channels::to`: the connection to a worker is one with pings (`virtax_program::watched_tcp_channel`). Without them an open exec or console of a machine waits for ever for a worker whose server's Linux ended.
- `client/src/route.rs`, `endpoint`: a connection to a control node has pings while a call is open. Without them `vx` itself waits for ever when the server it asked stops; with one server that is always the case.
- `cli/src/inside.rs`, `broken`, and `cli/src/machine.rs`: what `vx` says when an exec or a console that was open breaks off. Without it a person reads only that the connection broke, and may start again what still runs.
- The controls use `virtax/cli/src/storage.rs:637,382` for the boot disk and network, `machine.rs:505,619,859,809` to create, inspect, stop and start the same guest, and `ports.rs:140` for a direct TCP connection.
- Cleanup checks the label and ID before it releases a port or removes a machine, network or disk. See `virtax/cli/src/ports.rs:189,273`, `machine.rs:686,748` and `storage.rs:397,412,707,722`.
- With the prepared guest disk, `virtax/cli/src/storage.rs:653` copies it before the witness writes its marker.
- The outside caller listens with `vx machine console`, `virtax/cli/src/machine.rs:1242`. Without it the round only knows what the guest says that it printed. The line has to hold the number that was just asked for.
- The number of processors that the machine was made with is `shape.cpus` of `vx machine get`, `virtax/cli/src/machine.rs:619`. Without it a guest that lost a processor could leave it out of its answers.
- The disposable PostgreSQL machine uses the image environment option in `virtax/cli/src/words.rs:134-136`. The Redis machine passes its memory-only settings as command arguments in `virtax/cli/src/machine.rs:453-473`.
- The file test transfers a static binary over `vx machine exec --input` (`virtax/cli/src/inside.rs:130-154,221-228`). Its hash is checked in the guest before each execution.

Network after a crash (`raise/net`), changed:

- `Network::open_in_haste`, `worker/network/src/network.rs:343`, is new. It does what `Network::open` does: it makes the devices,
  loads the maps and the packet programs and pins them, once for the worker and once for the ingress node. Only the kernel's
  check of each program waits until something attaches that program. Without it the machines stand still while programs are
  checked that this server attaches nowhere. `Network::open` and all that virtax' own services do stays as it was.

Network after a crash (`raise/net`), called and not changed:

- `virtax-ingress single-node up`, `ingress/bin/src/single_node.rs:255`: makes namespace, veth, addresses, forwarding, rules
  and the hand-over of public ports. Without it nothing from outside reaches the ingress node.
- `Network::tap`, `worker/network/src/network.rs:904`: makes a machine's tap under its name, with its program and its entry.
  Without it the monitor has no card to give the machine.
- `Network::carry`, `worker/network/src/network.rs:1849`: puts the connections of machines back into the maps of the packet
  programs, as virtax does when a machine moves to another server. It works out times again for the clock of this Linux.
- `port_span` and `masquerade_span`, `worker/network/src/single_node.rs:344` and `:357`: the ports for connections to the
  outside, worked out as the worker does. With other ports an answer could arrive on a port that belongs to a caller.

The crash and the kept memory:

- `virtax/worker/kernel/c/main.c`, start and end of the module: call `virtax_still_start` and `virtax_still_end`. Without them the crash path writes down nothing and the server counts as not protected.
- `virtax/worker/kernel/c/page.c`, `virtax_page_new` and `virtax_page_put`: every page of a machine comes from the kept region and goes back to it. Without this a second Linux finds no machine's memory.
- `virtax/worker/kernel/c/store.c`, `virtax_store_offer`, `_lay`, `_set`, `_unzero`, `_take` and `_free`: a page gets its note before it can be found in its layer, and loses it when no layer has it. Without this a page is there and its place is not known.
- `virtax/worker/kernel/zig/write.zig`, `pages`: zeros laid over a page of a layer below are a page of their own, since the shared page of zeros has no note.
- `virtax/worker/kernel/c/fault.c`, `virtax_answer`: a page fault that finds the region full fails (SIGBUS). virtax's own answer would let the fault come again without end.
- `/dev/virtax-control`, request 17 (`keep_status` in `virtax/worker/kernel/zig/Keep.zig`), and `/sys/module/virtax_host/parameters/keep_state`: the second Linux loads the module with the `keep_at`, `keep_size` and `keep_room` of the one that ran, and these say whether it found what that one kept. Without them no machine goes on.

- `storage/src/lib.rs` `serve` takes the local store by `alone.rs` before anything else, and its last push does not wait after a crash while no worker came. Without the first, the storage server of the comeback and the one of the unit write to the same disks; without the second, the change from one to the other takes up to `push_before_stop_seconds`.
- `virtax/worker/kernel/c/page.c`, `virtax_page_new` and `virtax_page_put`: every page of a machine comes from the kept region and goes back to it. Without this a second Linux finds no machine's memory.
- `virtax/worker/kernel/c/store.c`, `virtax_store_offer`, `_lay`, `_set`, `_unzero`, `_take` and `_free`: a page gets its note before it can be found in its layer, and loses it when no layer has it. Without this a page is there and its place is not known.
- `virtax/worker/kernel/zig/write.zig`, `pages`: zeros laid over a page of a layer below are a page of their own, since the shared page of zeros has no note.
- `virtax/worker/kernel/c/fault.c`, `virtax_answer`: a page fault that finds the region full fails (SIGBUS). virtax's own answer would let the fault come again without end.
- `/dev/virtax-control`, request 17 (`keep_status` in `virtax/worker/kernel/zig/Keep.zig`), and `/sys/module/virtax_host/parameters/keep_state`: the second Linux loads the module with the `keep_at`, `keep_size` and `keep_room` of the one that ran, and these say whether it found what that one kept. Without them no machine goes on.
- The controls use `virtax/cli/src/storage.rs:637,382` for the boot disk and network, `machine.rs:505,619,859,809` to create, inspect, stop and start the same guest, and `ports.rs:140` for a direct TCP connection.
- Cleanup checks the label and ID before it releases a port or removes a machine, network or disk. See `virtax/cli/src/ports.rs:189,273`, `machine.rs:686,748` and `storage.rs:397,412,707,722`.
- With the prepared guest disk, `virtax/cli/src/storage.rs:653` copies it before the witness writes its marker.
- The outside caller listens with `vx machine console`, `virtax/cli/src/machine.rs:1242`. Without it the round only knows what the guest says that it printed. The line has to hold the number that was just asked for.
- The number of processors that the machine was made with is `shape.cpus` of `vx machine get`, `virtax/cli/src/machine.rs:619`. Without it a guest that lost a processor could leave it out of its answers.
- The disposable PostgreSQL machine uses the image environment option in `virtax/cli/src/words.rs:134-136`. The Redis machine passes its memory-only settings as command arguments in `virtax/cli/src/machine.rs:453-473`.
- The file test transfers a static binary over `vx machine exec --input` (`virtax/cli/src/inside.rs:130-154,221-228`). Its hash is checked in the guest before each execution.
- `storage/src/vhost/queue.rs` `run` asks `Gate::takes_new` before it takes a request. Without it a ring could read a change that another ring left open, answer it, and lose what came after when the change is done again. The gate gives each request of the disk a number that the table keeps, and does again what was open in that order. Without it a read on one ring could see half of a write on another that was taken before it.

- `storage/src/lib.rs` `serve` takes the local store by `alone.rs` before anything else, and its last push does not wait after a crash while no worker came. Without the first, the storage server of the comeback and the one of the unit write to the same disks; without the second, the change from one to the other takes up to `push_before_stop_seconds`. The one that takes over opens its pools (`pools::look`) and looks at what is kept before it tells the other one to stop. Without that, one that cannot serve leaves the machines without disks.

- `storage/src/engine/layer.rs` marks in the kept folder (`mark.rs`) how many batches of a log are written, before the last one is answered. `frozen_layer_once` and `live_layer_once` in `engine.rs` hold the log against it when a layer is opened. Without it a disk whose log lost its end is served as it was some writes earlier, and nothing says so.

- `storage/src/vhost/mod.rs` `reconsider` and `set_vring_call` call the machine of a kept disk once whenever a ring runs again. Without it a machine whose answer was in the used ring when the crash came, and the call for it not made, sleeps for ever if it asks nothing more.
- `worker/bin/src/work.rs`, `pass`: a machine that came back and that the cluster has on another worker since is not kept running here, as virtax does with every other machine that runs (`runs_elsewhere_by_mistake`). `Job::Reconcile` asks the monitor of a stopped machine why it ended (`Protection.ended`) before virtax would start it again from its disks.
- `worker/bin/src/work.rs`, `take`: a machine with the label `recovery=strict` is kept by a call of its own, started held and let run once it is protected (`worker/bin/src/work/protection.rs`). Without it such a machine runs unprotected on a full `/keep`.
- `worker/bin/src/work.rs`, the work of each machine: asks its monitor at every look whether the machine is protected, and `worker/bin/src/waiting.rs`, `Source::Unprotected`, shows why not. Without it an unprotected machine looks like a protected one.
- `worker/bin/src/work.rs`, `pass`: tells again what a machine shows for as long as it runs. The cluster forgets a machine's `waiting` text each time its phase changes.
