# Where virtax/ comes from

The folder `virtax/` is the source of [virtax](https://github.com/boxd-sh/virtax), version v0.1.18, commit `0f4ed9dccf6d9d2bd8edb43688d1fee419f07a7d`. It came in unchanged in one commit. Everything after that commit is ours.

Import commit: `3974462ed632602324c0edc6299b44e45d29667e`

- `tests/import.sh` compares the import with virtax's own repository: 2,395 files.
- `tests/ours.sh` lists what we changed in it since.
- `tests/module-gate.sh KERNEL` runs the gate of virtax's host module on a commit of ours. The gate must not be started in the folder `virtax/` itself: it needs a repository that begins at virtax, and the script makes one. Give it four processors that nothing else uses: on a busy machine the thread that puts pages away may not make room in the time that a call waits for it, and a test then fails with `NoRoom`. Such a run is no verdict on the module: run it again with nothing beside it.
