# What this uses and changes in virtax

In work. One line per virtax function that is called or changed on the path of a crash: file, line, and what breaks without it.

- `storage/src/engine/store.rs` writes live batches through in `LayerStore::write_local`; `write_chunk` still buffers fetched data.
- `storage/src/engine/layer.rs` starts a spare segment in `Layer::new` and releases it in `seal`.

- `storage/src/vhost/queue.rs` submits reads and changes through one `room::Gate` per disk. A span stays busy through `add_used`. Flush, discard and write zeroes fence all spans.

- `storage/src/vhost/inflight.rs` creates and checks the kept inode. `Device::set_vring_enable` in `vhost/mod.rs` rejects an uncovered queue.
