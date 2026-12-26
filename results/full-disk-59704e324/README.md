# A full disk costs a machine its protection and nothing else

25 December 2026, three rounds of one test on the build 59704e324c85, whose `virtax/` is that of the release byte for byte: `virtax/worker/vmm/tests/kept.rs::a_full_disk_costs_a_machine_its_protection_and_nothing_else`. docs/DESIGN.md names it for "`/keep` is full". It needs KVM and root, so no run on GitHub plays it, and before this there was no kept result of it.

It passed 3 of 3 times (`1.txt`, `2.txt`, `3.txt`). `../stops-59704e324/orders.txt` has the rule, part B. It was committed before.

Each round starts four machines of 64 MiB, each with a small disk of its own for what is kept (a tmpfs). 64 MiB of that disk have to stay free:

| Room on the disk beside the machine's memory and what has to stay free | What the machine is told | Its files |
|---|---|---|
| 8 MiB | no room for the files it is shown | one in the shared folder, and its own |
| 80 MiB, 12 of them taken by a rest of an older write | nothing about room | two in the shared folder, and its own |
| 2 MiB | no room for its records | none |
| none, and what has to stay free is missing too | no room for its records | none |

In all four the machine starts, writes and finds no wrong byte, and none of the room that has to stay free is taken. So the second case is the control for the other three: with room the lack of it is not named.

## A mistake in the list

`orders.txt` says of the second case that the machine "has to be called protected". That is wrong, and it was seen only when the results were read. The test asks that no lack of ROOM is named and that the files are there. The virtual server had no module of ours, so the machine was called not protected there too, for another reason: "nothing writes its processors down as the host's kernel ends: the host module has no device for it". The list stays as it was committed.

## The build and the place

The same programs and the same virtual server as in `../stops-59704e324/README.md`, right after the stops: commit 59704e324, `virtax/` d7497cfb643229cd62af2c4aca01148d564e8b75. The colour codes of the terminal are taken out of the three logs, nothing else.

## What this does not show

- The disk is full before the machine starts. A disk that fills up while a machine runs is another question.
- No Linux crashed here. A crash while the disk is full is asked by `tests/qemu/full.sh`.
