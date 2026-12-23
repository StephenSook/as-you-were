# What this uses and changes in virtax

In work. One line per virtax function that is called or changed on the path of a crash: file, line, and what breaks without it.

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

- `storage/src/vhost/queue.rs` `run` asks `Gate::takes_new` before it takes a request. Without it a ring could read a change that another ring left open, answer it, and lose what came after when the change is done again. The gate gives each request of the disk a number that the table keeps, and does again what was open in that order. Without it a read on one ring could see half of a write on another that was taken before it.

- `storage/src/lib.rs` `serve` takes the local store by `alone.rs` before anything else, and its last push does not wait after a crash while no worker came. Without the first, the storage server of the comeback and the one of the unit write to the same disks; without the second, the change from one to the other takes up to `push_before_stop_seconds`. The one that takes over opens its pools (`pools::look`) and looks at what is kept before it tells the other one to stop. Without that, one that cannot serve leaves the machines without disks.

- `storage/src/engine/layer.rs` marks in the kept folder (`mark.rs`) how many batches of a log are written, before the last one is answered. `frozen_layer_once` and `live_layer_once` in `engine.rs` hold the log against it when a layer is opened. Without it a disk whose log lost its end is served as it was some writes earlier, and nothing says so.

- `storage/src/vhost/mod.rs` `reconsider` and `set_vring_call` call the machine of a kept disk once whenever a ring runs again. Without it a machine whose answer was in the used ring when the crash came, and the call for it not made, sleeps for ever if it asks nothing more.
