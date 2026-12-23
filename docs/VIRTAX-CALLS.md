# What this uses and changes in virtax

In work. One line per virtax function that is called or changed on the path of a crash: file, line, and what breaks without it.

- `worker/vmm/src/vm/vcpu.rs`, `run`: every access of a processor to a device goes through `Buses::access`, which numbers it. Without the number a new monitor cannot tell an access that was made from one that was not.
- `worker/vmm/src/vm/pci.rs` (`Root`), `serial.rs` (`Port`), `hotplug.rs`, `processors.rs`, `virtio/mem.rs` (`Plugged`), `arch/x86_64/legacy.rs` (`Clock`), `virtio/vsock/connections.rs`: each writes its state down where it changes, under its own lock. Without one of them its device comes back as it was at the start.
- `worker/vmm/src/vm/mod.rs`, `Prepared::restore`: a machine that comes back is not told, its processors' open accesses are carried out before one of them runs, each queue is called once, and a disk whose storage server is missing does not stop it.
- `worker/vmm/src/vm/virtio/vhost_user.rs`, `VhostUserBlock::start`: the table of a kept machine's disk goes to the storage server with an answer asked for, before any queue. Without the answer a refusal would only be in the storage server's log, and requests could be made twice. The table is asked for in `VhostUserBlock::keep`, before the machine runs, and again in `before_start` or `before_repair` after a reset: the record has it before `activate` runs.
- `worker/vmm/src/storage.rs`, `Storage::attach`: the refusal `virtax.storage.NotServed` is told apart from the ones that are tried again. `Joins::ends` in `worker/vmm/src/vm/mod.rs` ends a machine that came back on that word. virtax lets a machine run on without a disk that another server has (`worker/bin/src/work.rs`, `runs_elsewhere_by_mistake`), and any machine that did not come back still does. Without it a machine could run on two servers.
- `worker/vmm/src/orders.rs`: the machine's order is written at its start and at each disk, card and size that is added or taken away.
- `worker/vmm/src/vm/mod.rs`, `Built::finish`: the machine's processors are given to the host module's `/dev/virtax-crash` before the first of them runs. Without it nothing of them is left after a crash of the server's Linux.
- `worker/vmm/src/vm/vcpu.rs`, `Processors::ask_to_write_down`: they are offered again while the machine runs, and `Gate` holds one processor back for each call. Without it a module that comes after the machine would never have it.
- The controls use `virtax/cli/src/storage.rs:637,382` for the boot disk and network, `machine.rs:505,619,859,809` to create, inspect, stop and start the same guest, and `ports.rs:140` for a direct TCP connection.
- Cleanup checks the label and ID before it releases a port or removes a machine, network or disk. See `virtax/cli/src/ports.rs:189,273`, `machine.rs:686,748` and `storage.rs:397,412,707,722`.
- With the prepared guest disk, `virtax/cli/src/storage.rs:653` copies it before the witness writes its marker.
- The outside caller listens with `vx machine console`, `virtax/cli/src/machine.rs:1242`. Without it the round only knows what the guest says that it printed. The line has to hold the number that was just asked for.
- The number of processors that the machine was made with is `shape.cpus` of `vx machine get`, `virtax/cli/src/machine.rs:619`. Without it a guest that lost a processor could leave it out of its answers.
- The disposable PostgreSQL machine uses the image environment option in `virtax/cli/src/words.rs:134-136`. The Redis machine passes its memory-only settings as command arguments in `virtax/cli/src/machine.rs:453-473`.
- The file test transfers a static binary over `vx machine exec --input` (`virtax/cli/src/inside.rs:130-154,221-228`). Its hash is checked in the guest before each execution.
