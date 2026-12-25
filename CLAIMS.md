# Claims

What this project says it does, and how far each sentence is shown. Only a PROVEN sentence may be used in a public text.

- PROVEN: code of this repository does it. The row names the code, the test and the result file.
- EARLIER: shown with throwaway programs before this repository's code existed. It is a reason to believe, not a result of this code.
- SPIKE: not shown yet.
- CUT: given up.

`python3 tests/claims.py` checks both tables on every change. A measured number in `README.md`, in `docs/` or in the page must be in `results/facts.json`, which `python3 tests/facts.py` makes from the result files.

| id | sentence | file | marker | test | result file | state |
|----|----------|------|--------|------|-------------|-------|
| IMPORT | virtax v0.1.19 came into this repository unchanged, all 2478 files. | docs/VIRTAX-IMPORT.md | Import commit: | tests/import.sh::different | results/import.txt | PROVEN |
| S7 | Three virtual servers with virtax crash within one second, and the cluster and the machines go on. | raise/next/src/machines.rs | pub async fn go_on | tests/rounds/test_cluster_sum.py::test_the_recorded_runs_say_what_their_summary_says | results/cluster-ours/summary.txt | PROVEN |
| S8 | A real server, not a virtual one, runs a virtax machine on. | raise/next/src/machines.rs | pub async fn go_on | tests/rounds/test_readme.py::test_the_real_server_went_on_and_the_controls_did_not | results/rented-2/again.txt | PROVEN |

## Without published raw files

No public text may use a sentence from here. Most of them were shown with throwaway programs, before the code of this repository was there.

| id | sentence | file | marker | test | result file | state |
|----|----------|------|--------|------|-------------|-------|
| P1 | A second Linux starts by itself after a panic and reads the dead one's memory. Virtual servers, 18 of 18; a real server with an Intel E810 card, 3 of 3. | - | - | - | raw files not published | EARLIER |
| P2 | It runs an unchanged Linux guest on in place, open TCP connection included. Our own small monitor, virtual servers, AMD processors, 26 of 26. | - | - | - | raw files not published | EARLIER |
| P3 | It grows back into the full server while the guest runs. Virtual servers, 7 of 7. | - | - | - | raw files not published | EARLIER |
| P4 | It can crash again, again without a restart. Virtual servers: three crashes in a row 7 of 7 times, ten in a row once. | - | - | - | raw files not published | EARLIER |
| P5 | Confirmed disk writes are there after the crash, for a file system on kept memory, 15 of 15. Not with virtax's storage server. | - | - | - | raw files not published | EARLIER |
| P6 | A neighbour's network card reads a crashed server's memory, also while its second Linux runs without the card's driver. Real servers, 3 of 3. | - | - | - | raw files not published | EARLIER |
| P7 | With both servers down and one restarted empty, a guest goes on from the other's memory. Our own small monitor, 7 of 7. | - | - | - | raw files not published | EARLIER |
| P8 | A dead server's memory votes, and a shut-out server cannot write late. Real network cards. | - | - | - | raw files not published | EARLIER |
| P9 | virtax's control log goes on with two of three servers dead. virtax's own code in one program, no real card and no real crash, 18 of 18. | - | - | - | raw files not published | EARLIER |
| P10 | virtax's memory module, changed, finds its layers, regions and pages again in a second kernel. Virtual servers, no machine running on it, 45 of 45 crashes. | - | - | - | raw files not published | EARLIER |
| P11 | A crashed server can talk to its neighbours through its old memory before any card driver is loaded. Real servers, 2 rounds. | - | - | - | raw files not published | EARLIER |
| S1 | A real virtax monitor goes on from kept memory in a second kernel. Virtual servers, 34 of 34 rounds. No worker, cluster, memory module or public port in it. | - | - | - | raw files not published | EARLIER |
| S4 | Confirmed disk writes are there after the crash with virtax's storage server. Shown in parts, not in one run with a real drive. | - | - | - | raw files not published | EARLIER |
| S3 | The crash path writes down the processors of a running machine out of KVM's own structs, the second Linux reads each value by its name, and a machine of virtax goes on with them. | raise/state/src/names.rs | pub const ALL: | raise/state/src/names.rs::a_name_that_is_missing_is_named | raw files not published | SPIKE |
| S9 | The same for a processor that was in the middle of an instruction which KVM carries out for it. | - | - | - | raw files not published | SPIKE |
| S5 | A connection through a public port goes on after the crash when the machine is the one that speaks before the caller. | raise/net/src/flows.rs | pub fn find | raise/net/src/flows.rs::a_callers_connection_is_kept_with_its_way_back | raw files not published | SPIKE |
| S6 | virtax's worker takes its machine back after the crash, and `vx machine exec` reaches the same life of it. | virtax/worker/bin/src/work/raised.rs | fn take_back | virtax/worker/bin/src/work/tests/raised.rs::a_machine_that_came_back_is_taken_back_without_a_start | raw files not published | SPIKE |
| S10 | On one kind of virtual server a machine made with virtax goes on after a crash of the server's Linux, with its memory, its open connections and every confirmed write, and both judges say so. | raise/next/src/machines.rs | pub async fn go_on | tests/rounds/test_again.py::test_the_silence_and_the_wait_after_it_are_two_numbers | raw files not published | SPIKE |
