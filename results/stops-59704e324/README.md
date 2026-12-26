# The stops in the middle of an access, asked again on the build 59704e324c85

25 December 2026. The release's `virtax/` is that of this build byte for byte. `results/stops` asked the same of the tree a64ffef5e2b3 on 23 December. The code that it asks about has changed since then (`virtax/worker/vmm/src/keep/access.rs` and its neighbours), so the whole series ran again. `orders.txt` has the list and the rule. It was committed before the first stop.

A debugger (bpftrace) stops a machine's monitor at exactly one of two places: when KVM has given it the access, or when it has made the access and KVM has not gone on. The monitor ends there, a new one goes on, and the test counts how often the device got the access.

| | Stops | The access was made |
|---|---|---|
| with the notes, 5 kinds of access at 2 places, 20 each | 200 | once in 200 of 200 |
| control: a new monitor that is not told how KVM left the processors | 30 | as often as `results/stops` says for each of the 10 cells |
| control: a new monitor that does not know of the old one's own mark | 30 | the same |

The three controls of one cell always agreed. 30 of the 60 stops of the controls made the access once, 18 made it twice and 12 not at all. Where a control makes it once, that cell does not need the note that the control leaves out. `tests/rounds/stops.sh table results/stops-59704e324` prints the table cell by cell. It is the same as the one in docs/KEPT.md. `stops.txt` is even byte for byte the file of `results/stops`: a line has only the kind, the number and the count of a stop, and no count differed. `meta` tells the two runs apart.

## The build

Commit 59704e324c8510093f8a6c4f6685b693088d2d46, tree e8f797fb14ecebd7b38677b40c85444551506083. The folder `virtax/` is d7497cfb643229cd62af2c4aca01148d564e8b75. The result holds for a later commit only if `git rev-parse COMMIT:virtax` says the same.

The test program was built with `cargo test --locked` from a clean checkout of that commit, on the computer that the virtual server runs on, and copied into it. The sums were compared there before the first stop:

- the test program `kept`: 6fadd2762da5adde74e814988708b922cd548bb5c252559b0e6ce19d4fd0370e
- the monitor `virtax-vmm` beside it: 75cec1a7cee357e3b2f8c9b7b2b3a76fee2182bd0c48d162bbe97d6bc850adfc

These are builds for tests, with debug checks. They are not the programs of the release archive.

`tests/rounds/stops.sh` is the one of this commit's branch: it can take a test program that was built elsewhere (`KEPT`). Otherwise it is the one of 59704e324.

## Where it ran

In a virtual server of `tests/qemu/server.sh`: Ubuntu 24.04, Linux 7.0.0-56-generic, bpftrace 0.20.2, 4 GiB of memory, without virtax and without our module. KVM ran inside KVM there, on an AMD EPYC 4345P. AVIC was off in it (`/sys/module/kvm_amd/parameters/avic` is `N`). It took from 21:14:00 to 21:15:33 UTC. Mounts, host name and `/etc/hosts` of the virtual server were the same after as before.

`rehearsal/` has one stop of each kind, made before the count to see that the programs start. It is in no number. All 10 of its stops made the access once.

## What this does not show

- No Linux crashed here. The monitor's own crash with the server is asked by the rounds with real machines (`results/vx` and others).
- Two places in time, not every one between them.
- One processor, by AMD, and KVM inside KVM.
