# Where virtax/ comes from

The folder `virtax/` is the source of [virtax](https://github.com/boxd-sh/virtax), version v0.1.21, commit `defc4b89c7bf02fb8206424f1e828d8444fabe9f`. It came in unchanged in one commit. What differs from that commit is ours.

Import commit: `38c71c1e61bb1b29cbc1a3efd1523c09bb3b511d`

Earlier import commits: `3974462ed632602324c0edc6299b44e45d29667e` (v0.1.18), `34a012b4f189629e1b08e8d0f232e2cc74b2e916` (v0.1.19), `8c6cc2907213d0598e1ebb25e6a12a202c57d366` (v0.1.20).

Its parent is `8c6cc2907213d0598e1ebb25e6a12a202c57d366`, the import of v0.1.20 (`29f53836edd998a25ee6ca6dd8ad66c9b3f6311c`). The parent of that import is `34a012b4f189629e1b08e8d0f232e2cc74b2e916`, the import of v0.1.19 (`bf8e61e60e770c839b10fc7e5bd153cf838e2e04`). The parent of that one is `3974462ed632602324c0edc6299b44e45d29667e`, the import of v0.1.18 (`0f4ed9dccf6d9d2bd8edb43688d1fee419f07a7d`), where this repository began. A new release comes in the same way: one commit on top of the last import that holds their files and nothing else, then a merge.

- `tests/import.sh` compares the import with virtax's own repository: 2,533 files.
- `tests/ours.sh` lists what we changed in it since.
- `tests/module-gate.sh KERNEL` runs the gate of virtax's host module on a commit of ours. The gate must not be started in the folder `virtax/` itself: it needs a repository that begins at virtax, and the script makes one. Give it four processors that nothing else uses: on a busy machine the thread that puts pages away may not make room in the time that a call waits for it, and a test then fails with `NoRoom`. Such a run is no verdict on the module: run it again with nothing beside it.

[What we kept, fitted and dropped in v0.1.21, and what changed at a crash](VIRTAX-0.1.21.md)
