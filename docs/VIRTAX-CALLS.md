# What this uses and changes in virtax

In work. One line per virtax function that is called or changed on the path of a crash: file, line, and what breaks without it.

- `virtax/worker/kernel/c/page.c`, `virtax_page_new` and `virtax_page_put`: every page of a machine comes from the kept region and goes back to it. Without this a second Linux finds no machine's memory.
- `virtax/worker/kernel/c/store.c`, `virtax_store_offer`, `_lay`, `_set`, `_unzero`, `_take` and `_free`: a page gets its note before it can be found in its layer, and loses it when no layer has it. Without this a page is there and its place is not known.
- `virtax/worker/kernel/zig/Region.zig`, `create` and `destroy`, `zig/freeze.zig`, `region`, `zig/control.zig`, `importLayer`, `receiveLayer` and `mapRegion`, `zig/storage.zig`, `virtax_storage_finish`, and `zig/Layer.zig`, `unlist`: each writes the change into the kept region's tables before it counts. Without this a second Linux finds pages and does not know whose they are.
- `virtax/worker/kernel/c/main.c`, `virtax_host_init`: a second Linux makes layers, regions and memories again from the tables and the notes before the module's devices are there (`zig/Keep.zig`, `virtax_keep_find`). A region comes back under the name, size, own layer, memory and place in it that it had, and a name given before the crash is never given to another region. One that does not come back is listed as refused, with the reason; it has no name there only where its own table entry is damaged. Where that Linux crashes on the way, or has too little memory, the next one finds the same. virtax's worker compares what the module lists with what it remembers (`virtax/worker/bin/src/work.rs`, `take_up`). Shown by: `worker/kernel/try/crash 7.0.0-56-generic names note-gone struct-page-gone layer-damaged region-damaged layer-of-a-file`, and `steps@250^NUMBER` for a second crash at each step of finding them.
- `virtax/worker/kernel/zig/merge.zig`, `region`, and `zig/Layer.zig`, `put`: a merged layer's entry names the layers that its pages have in their notes, and such a layer keeps its number after it is forgotten, until no merged layer names it. Without this the pages of a merged layer belong to no layer, or to another one that got the number. Shown by: `worker/kernel/try/crash 7.0.0-56-generic steps@NUMBER`, a crash at each step from a layer's making to its end.
- `virtax/worker/kernel/zig/write.zig`, `pages`: zeros laid over a page of a layer below are a page of their own, since the shared page of zeros has no note.
- `virtax/worker/kernel/c/fault.c`, `virtax_answer`: a page fault that finds the region full fails (SIGBUS). virtax's own answer would let the fault come again without end.
- `virtax/worker/kernel/zig/control.zig`, `createRegion` and `putAway`: a machine larger than what is free is refused with both numbers, and putting pages away is not permitted.
- `storage/src/engine/store.rs` writes live batches through in `LayerStore::write_local`; `write_chunk` still buffers fetched data.
- `storage/src/engine/layer.rs` starts a spare segment in `Layer::new` and releases it in `seal`.

- `storage/src/vhost/queue.rs` submits reads and changes through one `room::Gate` per disk. A span stays busy through `add_used`. Flush, discard and write zeroes fence all spans.

- `storage/src/vhost/inflight.rs` creates and checks the kept inode. `Device::set_vring_enable` in `vhost/mod.rs` rejects an uncovered queue.

- `storage/src/keep.rs` stands between the engine and the worker (`engine::Cluster`): it keeps each answer about an open disk before the engine uses it. `lib.rs` `serve` puts it there. `Engine` calls it in `warm_as_once`, `take_over_once`, `freeze`, `grow`, `release` and `resume`, and in `drop_volume_for`, `give_up_volume` and `let_go_removed` before a disk leaves what it has open. Without it a disk waits for a worker after a crash.

- `storage/src/vhost/queue.rs` `run` asks `Gate::takes_new` before it takes a request. Without it a ring could read a change that another ring left open, answer it, and lose what came after when the change is done again.
- `worker/vmm/src/vm/vcpu.rs`, `run`: every access of a processor to a device goes through `Buses::access`, which numbers it. Without the number a new monitor cannot tell an access that was made from one that was not.
- `worker/vmm/src/vm/pci.rs` (`Root`), `serial.rs` (`Port`), `hotplug.rs`, `processors.rs`, `virtio/mem.rs` (`Plugged`), `arch/x86_64/legacy.rs` (`Clock`), `virtio/vsock/connections.rs`: each writes its state down where it changes, under its own lock. Without one of them its device comes back as it was at the start.
- `worker/vmm/src/vm/mod.rs`, `Prepared::restore`: a machine that comes back is not told, its processors' open accesses are carried out before one of them runs, each queue is called once, and a disk whose storage server is missing does not stop it.
- `worker/vmm/src/vm/virtio/vhost_user.rs`, `VhostUserBlock::start`: the table of a kept machine's disk goes to the storage server with an answer asked for, before any queue. Without the answer a refusal would only be in the storage server's log, and requests could be made twice.
- `worker/vmm/src/orders.rs`: the machine's order is written at its start and at each disk, card and size that is added or taken away.
- `worker/vmm/src/vm/mod.rs`, `Built::finish`: the machine's processors are given to the host module's `/dev/virtax-crash` before the first of them runs. Without it nothing of them is left after a crash of the server's Linux.
- `worker/vmm/src/vm/vcpu.rs`, `Processors::ask_to_write_down`: they are offered again while the machine runs, and `Gate` holds one processor back for each call. Without it a module that comes after the machine would never have it.
