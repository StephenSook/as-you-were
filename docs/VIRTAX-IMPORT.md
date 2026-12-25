# Where virtax/ comes from

The folder `virtax/` is the source of [virtax](https://github.com/boxd-sh/virtax), version v0.1.19, commit `bf8e61e60e770c839b10fc7e5bd153cf838e2e04`. It came in unchanged in one commit. What differs from that commit is ours, but for one repair and its test in `virtax/cluster/src`, which are virtax's own and newer than v0.1.19: the line about `restore_rows` in [VIRTAX-CALLS.md](VIRTAX-CALLS.md) names where they come from.

Import commit: `34a012b4f189629e1b08e8d0f232e2cc74b2e916`

Earlier import commits: `3974462ed632602324c0edc6299b44e45d29667e` (v0.1.18).

Its parent is `3974462ed632602324c0edc6299b44e45d29667e`, the import of v0.1.18 (`0f4ed9dccf6d9d2bd8edb43688d1fee419f07a7d`), where this repository began. A new release comes in the same way: one commit on top of the last import that holds their files and nothing else, then a merge.

- `tests/import.sh` compares the import with virtax's own repository: 2,478 files.
- `tests/ours.sh` lists what we changed in it since.
- `tests/module-gate.sh KERNEL` runs the gate of virtax's host module on a commit of ours. The gate must not be started in the folder `virtax/` itself: it needs a repository that begins at virtax, and the script makes one. Give it four processors that nothing else uses: on a busy machine the thread that puts pages away may not make room in the time that a call waits for it, and a test then fails with `NoRoom`. Such a run is no verdict on the module: run it again with nothing beside it.
