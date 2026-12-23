# What this uses and changes in virtax

In work. One line per virtax function that is called or changed on the path of a crash: file, line, and what breaks without it.

- `worker/vmm/src/vm/vcpu.rs`, `run`: every access of a processor to a device goes through `Buses::access`, which numbers it. Without the number a new monitor cannot tell an access that was made from one that was not.
- `worker/vmm/src/vm/pci.rs` (`Root`), `serial.rs` (`Port`), `hotplug.rs`, `processors.rs`, `virtio/mem.rs` (`Plugged`), `arch/x86_64/legacy.rs` (`Clock`), `virtio/vsock/connections.rs`: each writes its state down where it changes, under its own lock. Without one of them its device comes back as it was at the start.
- `worker/vmm/src/vm/mod.rs`, `Prepared::restore`: a machine that comes back is not told, its processors' open accesses are carried out before one of them runs, each queue is called once, and a disk whose storage server is missing does not stop it.
- `worker/vmm/src/vm/virtio/vhost_user.rs`, `VhostUserBlock::start`: the table of a kept machine's disk goes to the storage server with an answer asked for, before any queue. Without the answer a refusal would only be in the storage server's log, and requests could be made twice.
- `worker/vmm/src/orders.rs`: the machine's order is written at its start and at each disk, card and size that is added or taken away.
- `worker/vmm/src/vm/mod.rs`, `Built::finish`: the machine's processors are given to the host module's `/dev/virtax-crash` before the first of them runs. Without it nothing of them is left after a crash of the server's Linux.
- `worker/vmm/src/vm/vcpu.rs`, `Processors::ask_to_write_down`: they are offered again while the machine runs, and `Gate` holds one processor back for each call. Without it a module that comes after the machine would never have it.
- `worker/bin/src/work.rs`, `pass`: calls `take_back` before it hands out work and before the worker answers whether it runs a machine, and hands out none for a machine that is left alone. Without it a machine that did not come back is started from its disks at once.
- `worker/bin/src/work.rs`, `start_now`: reads the machine's file and its label once more, at the start and again when the disks are open and the worker's view of the cluster follows. Without it any other way to a start would pass it by.
- `worker/bin/src/work.rs`, `take_in`: a monitor that waits for its machine's state is not ended, and one that was started for a machine is not taken as a spare one, while the machine has its file. Without it a worker that starts too early ends the machine that is about to come back.
- `worker/bin/src/work.rs`, `in_use`: the disks of a machine that is left alone stay held here. Without it they are let go as idle.
- `worker/bin/src/cluster.rs`, `Cluster::kept_strictly`, and `worker/bin/src/real.rs`: the worker reads a machine's label `recovery` from the cluster's record. Without it a machine that is to stand still is started from its disks after a reset.
- `worker/bin/src/waiting.rs`, `Source::Again`: the text a machine shows while it runs again without what it had. Without it a comeback and a start look the same.
- `control/bin/src/channels.rs`, `Channels::to`: the connection to a worker is one with pings (`virtax_program::watched_tcp_channel`). Without them an open exec or console of a machine waits for ever for a worker whose server's Linux ended.
- `client/src/route.rs`, `endpoint`: a connection to a control node has pings while a call is open. Without them `vx` itself waits for ever when the server it asked stops; with one server that is always the case.
- `cli/src/inside.rs`, `broken`, and `cli/src/machine.rs`: what `vx` says when an exec or a console that was open breaks off. Without it a person reads only that the connection broke, and may start again what still runs.
- `worker/bin/src/work.rs`, `take`: a machine with the label `recovery=strict` is kept by a call of its own, started held and let run once it is protected (`worker/bin/src/work/protection.rs`). Without it such a machine runs unprotected on a full `/keep`.
- `worker/bin/src/work.rs`, the work of each machine: asks its monitor at every look whether the machine is protected, and `worker/bin/src/waiting.rs`, `Source::Unprotected`, shows why not. Without it an unprotected machine looks like a protected one.
- `worker/bin/src/work.rs`, `pass`: tells again what a machine shows for as long as it runs. The cluster forgets a machine's `waiting` text each time its phase changes.
