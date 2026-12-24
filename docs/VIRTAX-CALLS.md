# What this uses and changes in virtax

In work. One line per virtax function that is called or changed on the path of a crash: file, line, and what breaks without it.

- Cluster installation uses `installer/src/up.rs:502` for preflight and `:565` to install controls. Each control needs its own address beside a worker or ingress (`:1542-1581`).
- `control/bin/src/network.rs:73-90` proposes a network and reads it from local state. Reading its ID through each control checks the same committed change on all three. Control health is empty in `cli/src/cluster.rs:135-145`.
- `control/bin/src/cluster.rs:328-336` returns membership and the observed leader. Check the running units too. A stopped member can still read as alive (`control/bin/src/health.rs:18-36`).
- The controls use `virtax/cli/src/storage.rs:637,382` for the boot disk and network, `machine.rs:505,619,859,809` to create, inspect, stop and start the same guest, and `ports.rs:140` for a direct TCP connection.
- Cleanup checks the label and ID before it releases a port or removes a machine, network or disk. See `virtax/cli/src/ports.rs:189,273`, `machine.rs:686,748` and `storage.rs:397,412,707,722`.
- With the prepared guest disk, `virtax/cli/src/storage.rs:653` copies it before the witness writes its marker.
- The outside caller listens with `vx machine console`, `virtax/cli/src/machine.rs:1242`. Without it the round only knows what the guest says that it printed. The line has to hold the number that was just asked for.
- The number of processors that the machine was made with is `shape.cpus` of `vx machine get`, `virtax/cli/src/machine.rs:619`. Without it a guest that lost a processor could leave it out of its answers.
- The disposable PostgreSQL machine uses the image environment option in `virtax/cli/src/words.rs:134-136`. The Redis machine passes its memory-only settings as command arguments in `virtax/cli/src/machine.rs:453-473`.
- The file test transfers a static binary over `vx machine exec --input` (`virtax/cli/src/inside.rs:130-154,221-228`). Its hash is checked in the guest before each execution.
- `virtax/cli/src/machine.rs:936-964` requests the live move to the requested worker. The caller reads placement and challenges the original sockets after each move.
- After a guest reset, `virtax/control/bin/src/cluster.rs:328-337` reads the elected leader and members. Check new Linux boot IDs and running workers separately because the member state can predate a reset.
- The plain cluster control requests two processors per guest and checks placement on each worker. `virtax/cluster/src/apply/place.rs:180-196` checks processor count per machine and free memory per worker.
- `virtax/sdk/rust/src/machine.rs:576-580,743-751` names the boot disk in the machine shape. The one-disk test records that ID separately from the marker read from the filesystem.
- After recording all eight outcomes, request the stops together by label and ID. `virtax/worker/bin/src/work.rs:36,11038-11051` waits up to ten seconds per busy region before another attempt. Waiting for one guest can delay the stop of the guest still using that region.
