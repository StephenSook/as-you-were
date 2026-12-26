# The tests that no job runs, run by hand

25 December 2026, in a virtual server on an AMD EPYC 4345P, as root, on the code of the build that `where.txt` names, the one before the release. It is a test server of `tests/qemu/server.sh` without virtax, with 4 GiB and 4 processors.

Four tests that our papers name need more than the public computers of a job give: root and a network, a drive or a machine of their own. Each was run by its name, and each passed. The files are of one run of each, and a run just before it had passed too.

| File | Test | What it needs |
|---|---|---|
| `raise-next.txt` | `door::tests::this_server_hears_a_machine_at_a_tap_without_a_door_also_when_it_is_down` | root, `/dev/net/tun`, `/dev/vhost-net` |
| `raise-next.txt` | `bare::tests::a_monitor_takes_such_a_tap_and_one_that_is_up_stays_as_it_is` | root, `/dev/net/tun` |
| `raise-next.txt` | `files::tests::a_full_disk_has_room_for_every_machine_when_the_spare_file_is_deleted` | root, a file system of its own |
| `kept.txt` | `a_full_disk_costs_a_machine_its_protection_and_nothing_else` | root, `/dev/kvm`, a small drive in memory |

To run one again, on a computer kept for tests: `cargo test --locked -- --ignored --exact <test>` in `raise/next`, and `cargo test --locked --package virtax-vmm --test kept -- --ignored --exact <test>` in `virtax/`.

## What this does not show

One run each, in debug builds. No server crashed here. The server had no module for the machines' memory, so `kept.txt` says of each machine that it is not protected. The test reads whether the full disk is among the reasons.
