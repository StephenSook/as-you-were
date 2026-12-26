# Claims

What this project says it does, and how far each sentence is shown. Only a PROVEN sentence may be used in a public text.

- PROVEN: code of this repository does it. The row names the code, the test and the result file, to the right of the sentence.
- EARLIER: shown with throwaway programs before this repository's code existed. It is a reason to believe, not a result of this code.
- SPIKE: not shown yet.
- CUT: given up.

`python3 tests/claims.py` checks all tables on every change, and each number in a PROVEN sentence against `results/facts.json`, which `python3 tests/facts.py` makes from the result files. The same holds for a measured number in `README.md`, in `docs/` or in the page. Each sentence names the kind of server and how many rounds there were. The headings and the sentences say which build it was.

## Shown on a real server, with de53afe1b208, the release

| id | sentence <img width="560" height="1" alt=""> | file | marker | test | result file | state |
|----|----------|------|--------|------|-------------|-------|
| S28 | The release runs a virtax machine on after the Linux of a rented real server panicked, with its memory and its caller's open connection: 3 of 3 crashes. <!-- fact: rented-3-went-on-metal-de53afe1-de53afe1 --> | raise/next/src/machines.rs | pub async fn go_on | tests/rounds/test_readme.py::test_the_real_server_went_on_with_the_release | results/rented-3/again.txt | PROVEN |
| S29 | Confirmed disk writes are there after those crashes, with virtax's storage server and on the server's own drives: 1,388 of 1,388. <!-- fact: rented-3-confirmed-before-on-disk-metal-de53afe1-de53afe1, rented-3-went-on-metal-de53afe1-de53afe1 --> | virtax/worker/storage/src/vhost/inflight.rs | pub fn recover | tests/rounds/test_readme.py::test_the_real_server_went_on_with_the_release | results/rented-3/again.txt | PROVEN |
| S30 | The caller of the judged machine heard nothing for 3,367 ms at the longest in these crashes. The caller of a third machine, over one old connection, heard nothing for 3,450 ms at the longest. <!-- fact: rented-3-longest-wait-judged, rented-3-longest-wait-third --> | raise/net/src/ground.rs | fn ask_often | tests/rounds/test_longest_wait.py::test_the_kept_list_is_what_the_files_say | results/rented-3/longest-wait.txt | PROVEN |
| S31 | Eight machines at once went on after one more crash of that server: 8 of 8, and 8 of 8 missed no trap of a hardware breakpoint. <!-- fact: rented-traps-2-went-on, rented-traps-2-whole --> | raise/next/src/machines.rs | pub async fn go_on | tests/rounds/test_claimed.py::test_eight_machines_counted_on_after_the_crash_with_the_release | results/rented-traps-2/facts.txt | PROVEN |

## Shown on a real server, with 59704e324c85, the build before the release

| id | sentence <img width="560" height="1" alt=""> | file | marker | test | result file | state |
|----|----------|------|--------|------|-------------|-------|
| S8 | A rented real server, not a virtual one, runs a virtax machine on after its Linux panicked, with its memory and its caller's open connection: 3 of 3 crashes. <!-- fact: rented-2-went-on-metal-59704e32-59704e32 --> | raise/next/src/machines.rs | pub async fn go_on | tests/rounds/test_readme.py::test_the_real_server_went_on_and_the_controls_did_not | results/rented-2/again.txt | PROVEN |
| S11 | With virtax v0.1.19 alone, on the same server and with the same three seeds, the machine went on after 0 of 3 crashes. <!-- fact: rented-controls-2-went-on-metal-plain-59704e32 --> | tests/rounds/judge.py | guest_restarted | tests/rounds/test_readme.py::test_the_real_server_went_on_and_the_controls_did_not | results/rented-controls-2/again.txt | PROVEN |
| S4 | Confirmed disk writes are there after the crash with virtax's storage server, on the server's own drives: 920 of 920 over the three crashes of S8. <!-- fact: rented-2-confirmed-before-on-disk-metal-59704e32-59704e32, rented-2-went-on-metal-59704e32-59704e32 --> | virtax/worker/storage/src/vhost/inflight.rs | pub fn recover | tests/rounds/test_readme.py::test_the_real_server_went_on_and_the_controls_did_not | results/rented-2/again.txt | PROVEN |
| S12 | Eight machines at once go on after a crash of the real server: 32 of 32, counted over 4 such crashes. With nothing left out on purpose 24 of 24 also missed no trap of a hardware breakpoint. <!-- fact: rented-traps-1-went-on, rented-traps-1-whole --> | raise/next/src/machines.rs | pub async fn go_on | tests/rounds/test_claimed.py::test_eight_machines_counted_on_after_each_crash_of_the_real_server | results/rented-traps-1/facts.txt | PROVEN |
| S6 | virtax's worker takes its machine back after the crash, and `vx machine exec` reaches the same life of it: 32 of 32 machines of S12, before the real server was started anew. <!-- fact: rented-traps-1-went-on --> | virtax/worker/bin/src/work/raised.rs | fn take_back | tests/rounds/test_claimed.py::test_vx_machine_exec_reached_them_before_the_server_was_started_anew | results/rented-traps-1/facts.txt | PROVEN |
| S5 | A connection through a public port goes on after the crash when the machine is the one that speaks before the caller. It was so in two of the three crashes of S8. <!-- fact: rented-2-went-on-metal-59704e32-59704e32 --> | raise/net/src/flows.rs | pub fn find | tests/rounds/test_claimed.py::test_the_machine_spoke_before_the_caller_in_two_of_the_three_crashes | results/rented-2/b-2/judged/rounds.jsonl | PROVEN |
| S3 | The crash path writes down the processors of a running machine out of KVM's own structs, the second Linux reads each value by its name, and a machine of virtax goes on with them: 3 of 3 crashes of the real server. <!-- fact: rented-2-went-on-metal-59704e32-59704e32 --> | raise/state/src/names.rs | pub const ALL: | raise/state/src/names.rs::a_name_that_is_missing_is_named | results/rented-2/again.txt | PROVEN |
| S13 | `raise status` says before a crash whether the machines are protected against it. It said yes before the three crashes of S8. With a part of ours left out it said no and why, and the machine went on after 0 of 2 crashes. docs/LIMITS.md names the cases in which its answer is wrong. <!-- fact: rented-2-went-on-metal-59704e32-59704e32, rented-controls-2-went-on-metal-59704e32-59704e32 --> | raise/arm/src/status.rs | println!("NOT PROTECTED: {why}") | tests/rounds/test_claimed.py::test_raise_status_said_before_the_crash_what_came_of_it | results/rented-controls-2/d-no-disk/raise-status.txt | PROVEN |
| S14 | The server's own system starts beside the running machines, with one processor less until the next start: 3 of 3 crashes of the real server. <!-- fact: rented-2-went-on-metal-59704e32-59704e32 --> | raise/first/src/main.rs | the server's own system starts beside the | tests/rounds/test_claimed.py::test_the_servers_own_system_ran_beside_the_machines | results/rented-2/b-1/raise-status-after.txt | PROVEN |
| P1 | A second Linux starts by itself after a panic and reads the dead one's memory: 3 of 3 crashes of the real server. <!-- fact: rented-2-went-on-metal-59704e32-59704e32 --> | raise/arm/src/load.rs | pub fn load( | tests/rounds/test_readme.py::test_the_real_server_went_on_and_the_controls_did_not | results/rented-2/again.txt | PROVEN |
| P2 | It runs the Linux that virtax v0.1.19 brings for its machines on in place, without a change in it, open TCP connection included: 3 of 3 crashes of the real server. <!-- fact: rented-2-went-on-metal-59704e32-59704e32 --> | raise/next/src/machines.rs | pub async fn go_on | tests/rounds/test_readme.py::test_the_real_server_went_on_and_the_controls_did_not | results/rented-2/again.txt | PROVEN |
| S27 | In the three crashes of S8 the caller of the machine heard nothing for 1,931, 2,029 and 2,019 ms. Of these, 785 to 813 ms passed until the first program of the second Linux ran, and another 1,037 to 1,062 ms until the drives, the network and the machine were back. <!-- fact: rented-2-went-on-metal-59704e32-59704e32, rented-2-silence-b-1, rented-2-silence-b-2, rented-2-silence-b-3, rented-2-within-linux, rented-2-within-back --> | raise/first/src/main.rs | The first program of the second Linux. | tests/rounds/test_two_seconds.py::test_the_kept_table_is_what_the_files_say | results/rented-2/two-seconds.txt | PROVEN |
| S15 | It costs something on a day without a crash. On the real server a synced write took 1.8 times as long as with virtax v0.1.19 alone, and the one exit of a processor out of its machine that we timed, for CPUID, 1.06 times. <!-- fact: rented-cost-1-write-ratio, rented-cost-1-exit-ratio --> | virtax/worker/storage/src/engine/store.rs | fn write_through( | tests/rounds/test_claimed.py::test_the_costs_are_reckoned_again | results/rented-cost-1/facts.txt | PROVEN |

## Shown on virtual servers, with the release, de53afe1b208

| id | sentence <img width="560" height="1" alt=""> | file | marker | test | result file | state |
|----|----------|------|--------|------|-------------|-------|
| S32 | A server's Linux crashes under a small Kubernetes (K3s, two nodes in two machines of that virtual server): the open sessions of `psql`, `redis-cli` and `curl` go on in 3 of 3 rounds, and Kubernetes sees no change of a node or a pod in 3 of 3. With virtax v0.1.19 alone it was 0 of 3 and 0 of 3. There Kubernetes got well by itself, and what was open or in memory was gone. <!-- fact: k3s-went-on-ours, k3s-kubernetes-saw-nothing-ours, k3s-went-on-plain, k3s-kubernetes-saw-nothing-plain --> | raise/next/src/machines.rs | pub async fn go_on | tests/rounds/test_k3s.py::test_the_six_rounds_say_today_what_they_said | results/k3s/again.txt | PROVEN |

## Shown on virtual servers, with 59704e324c85, the build before the release

| id | sentence <img width="560" height="1" alt=""> | file | marker | test | result file | state |
|----|----------|------|--------|------|-------------|-------|
| S7 | Three virtual servers with virtax crash within one second, and the cluster and the machines go on: 24 of 24 in three runs. With virtax v0.1.19 alone it was 0 of 24. <!-- fact: three-59704e324-all-went-on, cluster-plain-old-went-on --> | raise/next/src/machines.rs | pub async fn go_on | tests/rounds/test_cluster_sum.py::test_the_recorded_runs_say_what_their_summary_says | results/three-59704e324/all/summary.txt | PROVEN |
| S16 | One of three virtual servers crashes, and its machines go on there: 12 of 12 in three runs. <!-- fact: three-59704e324-one-went-on --> | raise/next/src/machines.rs | pub async fn go_on | tests/rounds/test_cluster_sum.py::test_the_recorded_runs_say_what_their_summary_says | results/three-59704e324/one/summary.txt | PROVEN |
| S17 | After a comeback a machine moves to another server with virtax's own live move, the crashed server is restarted, and the machine moves home, with one connection of its caller open all the time: 3 of 3 rounds, on virtual servers, with one machine that writes little. <!-- fact: away-ours-59704e324-went-on --> | virtax/worker/bin/src/work/raised.rs | fn take_back | tests/rounds/test_away_sum.py::test_the_recorded_rounds_say_what_their_summary_says | results/away/ours-59704e324/summary.txt | PROVEN |
| S25 | A machine is moved to another server in the middle of a download, and the server that it left crashes: the download goes on with each byte in 3 of 3 rounds with the build 59704e324c85, on virtual servers, with only the outside sending. With virtax v0.1.19 alone in 0 of 3. <!-- fact: away-crash-ours-59704e324-went-on, away-crash-plain-0.1.19-went-on --> | raise/net/src/flows.rs | names::LEFT => { | tests/rounds/test_away_crash_sum.py::test_the_recorded_rounds_say_what_their_summary_says | results/away-crash/ours-59704e324/summary.txt | PROVEN |
| S18 | No confirmed write is lost when the power goes and the drive forgets all or part of what was not flushed: none of 328,119 confirmed blocks, in 60 cuts of virtual servers whose `virtax/` was that of the release. The machine itself starts again from its disk. <!-- fact: forgets-2-blocks-lost, forgets-2-blocks-confirmed --> | virtax/worker/storage/src/engine/store.rs | fn write_through( | tests/rounds/test_claimed.py::test_the_power_cuts_are_counted_again | results/disk-forgets-2/count.txt | PROVEN |

## Shown on virtual servers, with a build before the release

| id | sentence <img width="560" height="1" alt=""> | file | marker | test | result file | state |
|----|----------|------|--------|------|-------------|-------|
| S10 | On one kind of virtual server a machine made with virtax goes on after a crash of the server's Linux, with its memory, its open connections and every confirmed write, and both judges say so: 5 of 5 crashes and 188 of 188 writes, with the build 00354d0e3820. <!-- fact: vx-went-on-qemu-00354d0e-00354d0e, vx-confirmed-before-on-disk-qemu-00354d0e-00354d0e --> | raise/next/src/machines.rs | pub async fn go_on | tests/rounds/test_arms.py::test_a_folder_of_judged_crashes_is_counted_again_too | results/vx/again.txt | PROVEN |
| S19 | Open sessions of `psql`, `redis-cli` and `curl` go on: 3 of 3 crashes of a virtual server, with the build 35828c8be2ca. With virtax v0.1.19 alone it was 0 of 3. <!-- fact: stock-went-on-ours, stock-went-on-plain --> | raise/next/src/machines.rs | pub async fn go_on | tests/rounds/test_stock.py::test_a_series_is_counted | results/stock/again.txt | PROVEN |
| S20 | When a processor of a virtual server hangs, Linux's own watchdog makes a panic of it, and the machines go on: 8 of 8 in the two runs with the last form of the test, with the build 00354d0e3820. <!-- fact: ways-to-die-ours-hang-went-on --> | raise/install/panic.conf | kernel.hardlockup_panic = 1 | tests/rounds/test_died_sum.py::test_the_recorded_runs_say_what_their_summary_says | results/ways-to-die/ours/summary.txt | PROVEN |
| S21 | On GitHub's public computers, with `./try` and the build 9f075e0ac7ff, the machine and its caller's connection went on after 21 of 22 judged crashes. After the other one the old connection was lost. An old connection was asked until 20.8 s after the crash at the longest, and 11 of 33 rounds ended without a verdict. <!-- fact: ours-public-carried-on, ours-public-not-judged, ours-public-last-answer-longest --> | raise/next/src/machines.rs | pub async fn go_on | tests/rounds/test_arms.py::test_the_facts_of_the_rounds_on_public_computers_are_counted_from_their_list | results/github-ours/all-rounds.txt | PROVEN |

## A check that the release has and 59704e324c85 has not

| id | sentence <img width="560" height="1" alt=""> | file | marker | test | result file | state |
|----|----------|------|--------|------|-------------|-------|
| S26 | A build with this check refuses a machine when a processor of the server that was at work for it stops while the crash path copies the machine's registers, and it says which one. The build of commit 56b716047 did so after both crashes of a virtual server in which a stop at such a moment was planted, and that of 1ffdd662f before it after both of its own. Where a second machine ran beside it, that one went on, once with each build. The build of 59704e324c85 has no such check, and took such a machine for whole. | raise/state/src/state.rs | stopped only when the copying had begun | tests/rounds/test_late_stop.py::test_the_rounds_with_an_installed_build_judged_again | results/late-stop/installed/l-2b.txt | PROVEN |

## Parts, each shown by itself

These are from builds before the release. S24 was asked again with a test build whose `virtax/` folder is that of the release. `results/facts.json` names a commit or a tree for each number. For a round that can be the commit of its tests, and then the summary beside it names the build that was installed.

| id | sentence <img width="560" height="1" alt=""> | file | marker | test | result file | state |
|----|----------|------|--------|------|-------------|-------|
| S22 | What the crash path writes down of a machine says the same as virtax's own save of it, but for timers that fired in between: 330 of 330 machines on virtual servers, each stopped wherever it was. No server crashed in it. <!-- fact: counted-state --> | raise/state/src/names.rs | pub const ALL: | tests/rounds/state.sh::check | results/state-4/compared.txt | PROVEN |
| S23 | A machine goes on when its server crashes while KVM is at one of 15 chosen places in its work on a processor of it, such as between taking an interrupt and handing it over: 30 of 30 rounds with one processor, 29 of 30 with two. Virtual servers, our own rig without virtax's worker. <!-- fact: counted-places, counted-places-two --> | virtax/worker/kernel/c/crash.c | virtax_crash_save | tests/rounds/test_processors.py::test_the_packed_rounds_are_counted_again | results/processors/count.txt | PROVEN |
| S24 | When a debugger ends the monitor in the middle of a machine's access to a device, a new monitor goes on and the access is made once: 200 of 200 stops, and 200 of 200 again with a test build whose `virtax/` folder is that of the release. No server crashed in it. <!-- fact: counted-stops --> | virtax/worker/vmm/src/keep/access.rs | pub fn answer_again( | virtax/worker/vmm/tests/kept.rs::a_write_to_a_port_is_made_once_where_kvm_would_repeat_it | results/stops-59704e324/stops.txt | PROVEN |
| P10 | virtax's memory module, changed, finds its layers, regions and pages again in a second kernel. Virtual servers: the memory of 20 of 20 machines had the same SHA-256 after the crash, and in the module's own crash tests 390 of 390 crashes, one at each step, and 1,000 of 1,000 at random moments came back as they must. No machine ran on in these. <!-- fact: layers-regions-the-same, module-crash-steps, module-crash-busy --> | virtax/worker/kernel/c/keep.c | virtax_keep_after_crash | tests/rounds/test_layers.py::test_recorded | results/module/layers.txt | PROVEN |
| IMPORT | virtax v0.1.19 came into this repository unchanged, all 2478 files. | docs/VIRTAX-IMPORT.md | Import commit: | tests/import.sh::different | results/import.txt | PROVEN |

## Without published raw files

No public text may use a sentence from here. P1, P2 and P10 above stood here too, with numbers from throwaway programs. Those numbers are gone from this page, because their raw files are not published.

### Not shown yet

S9 goes on from S3. S23 and S24 are two parts of it. The whole would be a server that crashes in the middle of such an instruction.

| id | sentence <img width="560" height="1" alt=""> | file | marker | test | result file | state |
|----|----------|------|--------|------|-------------|-------|
| S9 | The same for a processor that was in the middle of an instruction which KVM carries out for it. | - | - | - | raw files not published | SPIKE |

### Earlier steps, whose place S4 and S8 have taken

| id | sentence <img width="560" height="1" alt=""> | file | marker | test | result file | state |
|----|----------|------|--------|------|-------------|-------|
| P5 | Confirmed disk writes are there after the crash, for a file system on kept memory, 15 of 15. Not with virtax's storage server. | - | - | - | raw files not published | EARLIER |
| S1 | A real virtax monitor goes on from kept memory in a second kernel. Virtual servers, 34 of 34 rounds. No worker, cluster, memory module or public port in it. | - | - | - | raw files not published | EARLIER |

### Not in this release

P3 and P4 ran with an earlier build of ours, which grew back in another way. They say nothing of what this one does after a comeback ([`results/again`](results/again/README.md)). A second server that takes over the machines of a dead one out of its memory is not in it either: P6 to P9 and P11 are parts of that.

| id | sentence <img width="560" height="1" alt=""> | file | marker | test | result file | state |
|----|----------|------|--------|------|-------------|-------|
| P3 | It grows back into the full server while the guest runs. Virtual servers, 7 of 7. | - | - | - | raw files not published | EARLIER |
| P4 | It can crash again, again without a restart. Virtual servers: three crashes in a row 7 of 7 times, ten in a row once. | - | - | - | raw files not published | EARLIER |
| P6 | A neighbour's network card reads a crashed server's memory, also while its second Linux runs without the card's driver. Real servers, 3 of 3. | - | - | - | raw files not published | EARLIER |
| P7 | With both servers down and one restarted empty, a guest goes on from the other's memory. Our own small monitor, 7 of 7. | - | - | - | raw files not published | EARLIER |
| P8 | A dead server's memory votes, and a shut-out server cannot write late. Real network cards. | - | - | - | raw files not published | EARLIER |
| P9 | virtax's control log goes on with two of three servers dead. virtax's own code in one program, no real card and no real crash, 18 of 18. | - | - | - | raw files not published | EARLIER |
| P11 | A crashed server can talk to its neighbours through its old memory before any card driver is loaded. Real servers, 2 rounds. | - | - | - | raw files not published | EARLIER |
