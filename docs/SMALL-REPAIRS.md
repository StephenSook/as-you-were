# Small repairs: in the hand-in or not

The readings of my code from 25 to 27 December found small faults. Each one is below, with what was decided for the hand-in. The programs of the hand-in are those of commit 16489dd1d8. That one and 2731ed5ab below are lab commits, not public under these ids ([their ids here](COMMITS.md)).

- **In** means that the repair is in those programs or their tests now. The last column names the test that holds it.
- **Out** means that it is not. The programs of the hand-in stay as they are: the gates and the crash series after them ran on these programs, and a change to a program needs all the gates again. So a repair that changes a program waits.

| # | What | In or out | Why | Where it is tested |
|---:|---|---|---|---|
| 1 | A patch that has the kernel module decide about a late stop without counters. It lies outside the tree. | Out | The patch changes the module, and the module is one of the programs. | |
| 2 | Two parts of virtax's tree had no test: an access is marked before its device has it, and a counter is scaled as KVM does it. | In | Tests only (2731ed5ab). | `virtax/worker/vmm/src/keep/access.rs` `an_access_has_its_number_and_then_its_mark_before_the_device_has_it`; `virtax/worker/vmm/src/vm/arch/x86_64/crashed.rs` `kvm_s_clock_goes_on_only_where_it_is_the_date` |
| 3 | An older record of the load got a reason that was not true: that the processor had changed. | In | 7685eb08d. | `raise/arm/src/load.rs` `a_processor_that_offers_something_else_is_a_reason` |
| 4 | `raise status` could say yes where Linux had given up the processors' time counter ("Marking TSC unstable" in its log). | In | The check is there. | `raise/arm/src/server.rs` `time_counters_that_linux_gave_up_are_a_reason` |
| 5 | `raise-net put` could open the network before the node's own address is the source of the routes. On a server whose address in the cluster is on a VLAN, that would take about 10 s from the silence. | Out | It changes `raise-net put`, and it was not tried. <!-- not a result: two plays, not counted --> | |
| 6 | `raise-net take` refuses a server whose way out for machines is a bond or a VLAN. Then there is no second Linux. | Out | It changes `raise-net`. `docs/LIMITS.md` says it. | |
| 7 | A card with a dot in its own name was said to be no card. | In for a dot (9f5160587). A card that virtax knows by its second name was not looked at again here. | | `raise/net/src/known.rs` `a_node_on_a_device_that_is_not_put_back_waits_for_it` |
| 8 | The line of `raise status` that the timer which looks for the second Linux has stopped came also on a server that had not started once with mine, and the way out that it named did not work when the generator was gone. | In | | `raise/arm/src/server.rs` `a_timer_that_systemd_has_lost_is_missed` |
| 9 | A check script of mine that is empty ended with 0, and that counted as right. | In: each of the six check scripts that `raise status` runs has to print its word last (b6d5bad3b). Out: other scripts of the release are still trusted by their exit alone, for example `arm.sh same`, and `role.sh`'s answer in `install.sh`. | The rest changes the scripts of the release. Each of them is in the archive whose SHA-256 is in `release.txt`. | `raise/arm/src/server.rs` `a_check_that_is_not_whole_is_a_reason` |
| 10 | When `raise-net status` still ended with 1 after 120 s, `arm.sh` wrote all its lines as reasons, notes and left-out lines too. | In | <!-- not a result: a setting of arm.sh --> | `tests/qemu/test_arm.py` `test_only_the_reasons_of_the_network_are_written_down` |
| 11 | A note promised "some seconds longer than with a card". | In | 038451768. | `raise/net/src/known.rs` `a_node_on_a_device_that_is_not_put_back_waits_for_it` |
| 12 | `follow::status()` put reasons, notes and left-out lines together without a test of its own that runs everywhere. | In | `told()` takes the three (753b32fa5). | `raise/net/src/follow.rs` `only_a_reason_makes_the_status_a_no` |
| 13 | When `raise-net put` ends in the middle, its nft table and its mark stay until the next start. | Out | It changes `raise-net`. | |
| 14 | The silence on a real server could be at most 0.57 s shorter in the network's own step: the loading of its kernel modules takes 493 to 501 ms. | Out | It changes the image of the second Linux, and which module takes how long was not measured. <!-- not a result: read in the three rounds of results/rented-2 --> | |
| 15 | `install.sh` left a file alone when only its mode differed. | In | a7544a76c. | `tests/qemu/test_write.py` `test_a_program_that_lost_its_mode_gets_it_back` |
| 16 | `raise arm --image` took an image without `init`, or with a folder of that name, and without the list of the release also an empty program. | In | | `raise/arm/src/archive.rs` `a_program_has_content_and_the_right_to_run` and `a_folder_is_no_file_and_an_empty_file_is_one` |
| 17 | An image that brings its own `raise/kvm` or `raise/host`. | In | | `raise/arm/src/load.rs` `an_image_that_was_made_by_hand_has_to_have_each_program_and_nothing_of_this_server` |
| 18 | An update that broke off between the list and `raise-state`: nothing is loaded until the installer runs again. | Out | It says so, and it is not worth a change by itself. | |
| 19 | A machine whose thread was out of `KVM_RUN` on a processor that stopped late was refused, though it could go on. | In | 61e418abf. | `raise/state/src/state.rs` `a_thread_outside_of_kvm_run_may_have_been_on_a_processor_that_stopped_late` |
| 20 | The note for an ingress node that takes its callers on a bond, a bridge or a VLAN said that callers wait. That was too good for a caller that is silent. | In: the note says that a connection comes back when its caller sends something (516c18423). Out: `raise-net put` does not copy those connections before it asks for the names of the edges. | The rest changes `raise-net put`. | `raise/net/src/known.rs` `a_node_on_a_device_that_is_not_put_back_waits_for_it` |
| 21 | A mask, a folder or a stub with content in place of my generator was not seen by `kept.sh`. | In | | `tests/qemu/test_kept.py` (5 tests) |
| 22 | A program of mine deleted from `/usr/lib/raise`: `raise status` went on to say yes. | In | e5907f5a8. | `raise/arm/src/release.rs` `a_program_of_ours_on_the_drive_is_looked_at_too` |
| 23 | With two edges that are no cards, the note named the first one only. | In | 9c88c9bb4. | `raise/net/src/known.rs` `a_node_on_a_device_that_is_not_put_back_waits_for_it` |
| 24 | Installed and not restarted: `raise status` named ways out that cannot work before the restart. | In | 3b59e0539. | `raise/arm/src/status.rs` `before_the_first_start_that_start_is_the_way_out` |
| 25 | A test of the kernel's type names asked a kernel other than `7.0.0-*-generic` for every name. | In: the test says NOT RUN and why. With `RAISE_BTF` set it always asks (5d15a7528). | | `raise/state/src/names.rs` `another_kernel_is_asked_for_its_types_only_when_it_is_named` |
| 26 | 34 tests of `tests/hundred/test_hundred.py` failed in the fixture that they share. That was seen twice, both times under load beside other jobs. Alone they pass. | Out | Nothing to repair is known, and the cause is not known. | |

The commits named in the third and fourth columns are ancestors of 16489dd1d8.
