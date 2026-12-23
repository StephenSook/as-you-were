# What this uses and changes in virtax

In work. One line per virtax function that is called or changed on the path of a crash: file, line, and what breaks without it.

- `cluster/src/apply/rescue.rs` checks placement and boot before reserving an owner number. The reservation survives a reload.
- `cluster/src/apply/switch.rs` checks every disk and carries its live layer and held segments with placement in one change.
- `cluster/src/apply/order.rs` checks strict reports before advancing a worker's report sequence.
- `cluster/src/state/machines.rs` counts strict placements on writes and reload. A cluster without one skips rescue lookups.
- `cluster/src/proposer.rs` checks for a node key on local and forwarded strict proposals. Replay uses only agreed data.
- The keeper serves `virtax.cluster.Nodes/Card` with `cluster/src/proof.rs` on the storage network. Without that proof a peer gets no card grant.

- The controls use `virtax/cli/src/storage.rs:637,382` for the boot disk and network, `machine.rs:505,619,859,809` to create, inspect, stop and start the same guest, and `ports.rs:140` for a direct TCP connection.
- Cleanup checks the label and ID before it releases a port or removes a machine, network or disk. See `virtax/cli/src/ports.rs:189,273`, `machine.rs:686,748` and `storage.rs:397,412,707,722`.
- With the prepared guest disk, `virtax/cli/src/storage.rs:653` copies it before the witness writes its marker.
- The outside caller listens with `vx machine console`, `virtax/cli/src/machine.rs:1242`. Without it the round only knows what the guest says that it printed. The line has to hold the number that was just asked for.
- The number of processors that the machine was made with is `shape.cpus` of `vx machine get`, `virtax/cli/src/machine.rs:619`. Without it a guest that lost a processor could leave it out of its answers.
- The disposable PostgreSQL machine uses the image environment option in `virtax/cli/src/words.rs:134-136`. The Redis machine passes its memory-only settings as command arguments in `virtax/cli/src/machine.rs:453-473`.
- The file test transfers a static binary over `vx machine exec --input` (`virtax/cli/src/inside.rs:130-154,221-228`). Its hash is checked in the guest before each execution.
