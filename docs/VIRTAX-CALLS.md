# What this uses and changes in virtax

In work. One line per virtax function that is called or changed on the path of a crash: file, line, and what breaks without it.

- Cluster installation uses `installer/src/up.rs:502` for preflight and `:565` to install controls. Each control needs its own address beside a worker or ingress (`:1542-1581`).
- `control/bin/src/network.rs:73-90` proposes a network and reads it from local state. Reading its ID through each control checks the same committed change on all three. Control health is empty in `cli/src/cluster.rs:135-145`.
- `control/bin/src/cluster.rs:328-336` returns membership and the observed leader. Check the running units too. A stopped member can still read as alive (`control/bin/src/health.rs:18-36`).
