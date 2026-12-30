# What is in `tests/`

Begin with one recorded crash and ask both judges about it. It needs Linux, Python 3.12 and Go, and no server:

    python3 tests/rounds/record.py results/witness-checks/1-panic

That one is virtax alone, so they say FAIL. `./try` in the root of the repository makes a virtual server on your own computer and crashes it.

- [`rounds/`](rounds/README.md) plays the crashes, holds the two judges, `judge.py` and `recheck.go`, and tests them.
- [`second-count/`](second-count/README.md) counts the eight crashes of the real server in `results/rented-2` and `results/rented-controls-2` once more. Its program was written from the raw files alone, without a look at the judges.
- [`commit/`](commit/README.md) crashes a server with the answer to a COMMIT of Postgres, and looks for the row on the drive alone. [Twenty rounds of our build and five of virtax alone](../results/commit/README.md) are counted.
- `qemu/` makes the virtual servers that may die, and tests the installer and the release on them.
- `metal/` puts a rented server in the place of a virtual one. `raid/` is for a server with two drives.
- [`live/`](live/README.md) crashes a rented server on a schedule that is public before, and sends what came of it to the live page.
- `hooks/` lays the two patches of [docs/HOOKS.md](../docs/HOOKS.md) on virtax's own tree and tries them on a virtual server.
- `strict/` tests the gate at which answers of a machine can wait. No worker closes it yet ([docs/HOLD.md](../docs/HOLD.md)). [`pictures/`](pictures/README.md) draws the pictures of the pages.
- `ci/` has what GitHub runs on each change: `jobs.txt` names the jobs, and `selftest.sh` plants a fault for each check.
- `facts.py` and `claims.py` hold the numbers and sentences of the pages against the raw files. `ours.sh` lists what we changed in virtax.

The tests of the programs lie beside their code: `cargo test` in `raise/`, in `raise/net/`, in `raise/next/` and in `virtax/`.
