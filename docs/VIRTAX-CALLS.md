# What this uses and changes in virtax

In work. One line per virtax function that is called or changed on the path of a crash: file, line, and what breaks without it.

- `storage/src/engine/store.rs` writes live batches through in `LayerStore::write_local`; `write_chunk` still buffers fetched data.
- `storage/src/engine/layer.rs` starts a spare segment in `Layer::new` and releases it in `seal`.
