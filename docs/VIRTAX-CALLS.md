# What this uses and changes in virtax

In work. One line per virtax function that is called or changed on the path of a crash: file, line, and what breaks without it.

- `cluster/src/apply/rescue.rs` checks placement and boot before reserving an owner number. The reservation survives a reload.
- `cluster/src/apply/switch.rs` checks every disk and carries its live layer and held segments with placement in one change.
- `cluster/src/apply/order.rs` checks strict reports before advancing a worker's report sequence.
- `cluster/src/state/machines.rs` counts strict placements on writes and reload. A cluster without one skips rescue lookups.
- `cluster/src/proposer.rs` checks for a node key on local and forwarded strict proposals. Replay uses only agreed data.
- The keeper serves `virtax.cluster.Nodes/Card` with `cluster/src/proof.rs` on the storage network. Without that proof a peer gets no card grant.
