# The disk rounds, asked again on the build 59704e324c85

25 December 2026. The release's `virtax/` is that of this build byte for byte. `results/disk-kept` asked the same of the tree 39995fde18ce on 24 December. The storage server has changed since then, and so have `tests/rounds/disk.sh` and `disk_judge.py`, so all 28 rounds ran again, and each control once more. The list and the rule are in `../stops-59704e324/orders.txt` (D1 and D2). They were committed before the first round.

In each round the Linux under a real storage server crashes while a disk of a machine is written, and it starts again. The caller counts what it was told is written and is not there afterwards.

| Rounds | What happens | Result |
|---|---|---|
| `written`, 3 | 20,000 blocks, each written and flushed, then the crash | nothing lost in 3 of 3 |
| `others`, 25: unsynced, grown, frozen and back 3 each, storm 10 | the scenarios that `disk.sh` describes | nothing lost, unanswered or written twice in 22 of 22 |
| the other 3 of `others`: elsewhere | another server has the disk by then | refused in 3 of 3, as it must be |

The controls, each with one part of the code taken out (`tests/rounds/disk-broken`), or with the list of open requests thrown away at the crash:

| Control | Went wrong |
|---|---|
| `control-cached-writes`, scenario written | 2 of 2 |
| `control-unsynced-recovery`, scenario unsynced | 1 of 1 |
| `control-answer-once`, scenario frozen | 1 of 1 |
| `control-word-not-kept`, scenario elsewhere | 1 of 1: the disk was served, and must not be |
| `list-thrown-away`, scenario storm-used-index | 8 of 10 |

`python3 tests/rounds/disk_judge.py results/disk-kept-59704e324/written` says the verdict of a folder again from what each life said.

## The build and the place

Commit 59704e324c8510093f8a6c4f6685b693088d2d46, tree e8f797fb14ecebd7b38677b40c85444551506083 (it is in each `meta`), the folder `virtax/` d7497cfb643229cd62af2c4aca01148d564e8b75. The script built the test program from a clean checkout on the computer that the virtual servers run on, with `cargo test --locked`. It is a build for tests, not the program of the release archive. As it was put into the virtual servers it has the sum:

- in `written`, `others` and `list-thrown-away`: ef78948c58711e0a3c7d785783ccee8442adb3713603af7e4bd80fcbceb26c6f
- in the four other controls another one each: bd96e1267a09 (cached-writes), 8f272069e699 (unsynced-recovery), e944b68d87a2 (answer-once), e0fe003d526c (word-not-kept)

It ran in the virtual servers that `disk.sh` makes, with Linux 7.0.0-56-generic, on an AMD EPYC 4345P. The rounds took from 21:59:56 to 22:01:45 and from 22:04:17 to 22:13:01 UTC.

## What this does not show

- No whole virtax and no guest is in it: the machine is a caller of the storage server's own test program, and the pool is a file on the same drive.
- A crash here is a crash of Linux. The memory stays, and the drive keeps all that it was given. A loss of power is another question (`results/disk-power`).
- `grown` and `back` have no control of their own, here or in the older results.
- A storm draws the moment of its crash anew, so no round is a copy of an older one.
