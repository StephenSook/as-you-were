# Two rented servers of one cluster crash at once

The plan was public before the first crash: [plan.txt](plan.txt) and its addenda 1 to 5. One counted run was played,
real-1, and it did not pass. So the rest were not played, as plan.txt says: "What ends it: the first counted run that is
not passed (the rest are not played, and the page says why)". Not played: real-2, real-3 and the control real-plain-1,
virtax v0.1.19 alone on the same servers.

**real-1, as it came.** Servers 2 and 3 crashed at the same moment, with four machines on each. Server 1 stayed up. What
the judges say of it, from [summary.txt](summary.txt):

```
run real-1, NOT as planned
machine 1 on worker-2, moved there from worker-3, 98.8 s old: PASS crash_survived; confirmed 350 (184 before the order to crash, 199 until the panic was seen), on its disk 350; marker True; silent for 1.7 s
machine 2 on worker-2, 101.0 s old: PASS crash_survived; confirmed 253 (134 before the order to crash, 145 until the panic was seen), on its disk 253; marker True; silent for 2.0 s
machine 3 on None, None s old: INCOMPLETE missing_meta; confirmed 212 (None before the order to crash, 208 until the panic was seen), on its disk None; marker None; started again after ? s
machine 4 on worker-3, 101.0 s old: FAIL guest_restarted, wrong_word, connection_reset, machine_started_again, server_crashed_again; confirmed 155 (142 before the order to crash, 152 until the panic was seen), on its disk 156; marker True; started again after 200.3 s
  after 60 s `vx machine get` says: running, waiting for: nothing
machine 5 on worker-2, 91.9 s old: PASS crash_survived; confirmed 341 (181 before the order to crash, 196 until the panic was seen), on its disk 341; marker True; silent for 2.0 s
machine 6 on worker-2, made from a point, 80.5 s old: PASS crash_survived; confirmed 257 (133 before the order to crash, 144 until the panic was seen), on its disk 257; marker True; silent for 1.7 s
machine 7 on None, None s old: INCOMPLETE missing_meta; confirmed 208 (None before the order to crash, 204 until the panic was seen), on its disk None; marker None; started again after ? s
machine 8 on worker-3, 89.3 s old: FAIL guest_restarted, wrong_word, connection_reset, machine_started_again, server_crashed_again; confirmed 151 (138 before the order to crash, 148 until the panic was seen), on its disk 152; marker True; started again after 200.3 s
  after 60 s `vx machine get` says: running, waiting for: started again from its disks: this server's Linux ended and the machine was not brought back, 2026-12-28T12:18:44Z
one more machine on worker-2: it ran 8.1 s after the order, and it answered
planned: server 1 stays up, and the other two crash at once
server 2: crashed after 232.9 s, came back by second_linux
server 3: crashed after 232.7 s, came back by second_linux
last panic 0.63 s, leader 2.42 s, server 2 login 7.11 s, server 2 virtax 7.67 s, server 3 login 64.68 s, server 3 virtax 65.26 s
the crash met 7 requests and 1 lines of a guest
virtax called worker-3 dead after 27.3 s
leader: ctl-1 before, ctl-1 after
FAIL: 4 of 8 machines went on; guest_restarted; wrong_word; connection_reset; machine_started_again; server_crashed_again; not shown: other_machines, missing_one_of_each, missing_one_story, missing_every_server
```

- Server 2: its four machines went on, the one that was moved there before and the one made from a point among them. After
  the crash one more machine was made on it, and it answered. <!-- fact: rented-cluster-new-answered -->
  It ran 8.1 s after the order. <!-- fact: rented-cluster-new-ready-s -->
- Server 3: its second Linux began, and then it stopped, while the driver of the network card (an Intel card of the E800
  series, driver `ice`) started. Then the server started over in the usual way, and its four machines were lost. From its
  console, [real-1-server-3-console.txt](real-1-server-3-console.txt). The port that the console names right after the
  fault, 0000:01:00.1, is the one of the private network, which the cluster used in both rounds: on server 3,
  `ethtool -i enp1s0f1np1` says `bus-info: 0000:01:00.1`, and both of its private addresses are on enp1s0f1np1. The
  fault itself was in the card's other port, 0000:01:00.0, as I read it now (the correction below).

```
[    0.993387] Oops: general protection fault, probably for non-canonical address 0xdead000000000122: 0000 [#1] SMP NOPTI
[    1.068233] RIP: 0010:ice_flow_rem_entry+0x39/0xb0 [ice]
[    1.175700] Call Trace:
[    1.180859]  ice_fdir_erase_flow_from_hw.constprop.0+0xd3/0x1a0 [ice]
[    1.188135]  ice_fdir_release_flows+0x1e/0x30 [ice]
[    1.193649]  ice_init_fdir+0x12c/0x180 [ice]
[    1.198480]  ice_load+0x36c/0x4a0 [ice]
[    1.202826]  ice_probe+0x2bb/0x4d0 [ice]
[    1.207270]  local_pci_probe+0x47/0xb0
[    1.359365] Kernel panic - not syncing: Fatal exception
```

- Two machines of server 3 left no record of the crash. So the run itself is not whole, and [summary.txt](summary.txt)
  counts none of its machines as one that went on. <!-- fact: rented-cluster-went-on -->

**The round before it.** The same shape on the same servers, not counted, passed: practice-2 in
[`rented-cluster-practices`](../rented-cluster-practices/). There all eight machines went on
<!-- fact: rented-cluster-practices-went-on --> and the ninth answered.
<!-- fact: rented-cluster-practices-new-answered -->
So of 2 rounds of this shape on these servers, 1 passed. <!-- not a result: practice-2 and real-1, the only two -->

**Corrected on 28 December 2026, after this page was public.** It said that the driver stopped while it set up
0000:01:00.1, the port that carried the cluster. I have read the driver's source since then: Linux 7.0, and Ubuntu's
changes for 7.0.0-56.56~24.04.1, which leave these functions as they are. The lines that name 0000:01:00.1 come from a
step after the one that failed, and 10 ms after the fault. So that port had passed it, and the fault was in the other
one. <!-- not a result: read in the source and off one console -->

**What stopped it, as I read it.** The driver makes four rules by which the card sorts packets. When it cannot make one
of the last three, it takes back those that it has, and it takes the first one back twice
(`ice_fdir_erase_flow_from_hw`). The console shows such a second removal. **What set it off is not known:** no line says
which rule could not be made, or why. The fault was seen once, and I did not bring it about again. In practice-2 both
second Linuxes came up, and in real-1 that of server 2 did. <!-- not a result: read in the source, not played -->

**LIMITS, from this one run:** on these servers the second Linux did not always come up. Once, the driver of the network
card stopped it while it set up one of the card's two ports, and then the machines of that server were lost. How often
this happens is not known.

**What else is in these runs.** Each run counts from its first order to crash. None is played again, and nothing was put
right by hand. The usual restarts of each server are counted by tests/metal/server.sh before each order goes out: 9 of 16
for server 2 and 8 of 16 for server 3 at the end of the runs. <!-- not a result: the count of the run, in real-1.txt -->
Server 3's start after its own panic is no usual restart of ours. Crashes: 3 of each, one before virtax was there,
practice-2 and real-1. <!-- not a result: the plan's count --> After the plan's runs, on 28 December, our cluster was
taken off server 3, and both servers were restarted once in the usual way through tests/metal/server.sh, which makes 10
for server 2 and 9 for server 3. <!-- not a result: the count after the runs -->

The servers fetched the release over plain HTTP from server 1, on the private network. Only server 1 checked what it
fetched against the list of sums that came to it by ssh. On the servers, each round held their four programs against the
release's own list (`programs.txt` of the run), and after the install of 28 December, 07:29 UTC, every installed file was
held against the verified release by sums carried over ssh: 35 of 35, as point 5 of addendum 2 says.
<!-- not a result: addendum 2 -->
The shared pool on server 1 is an NVMe over TCP target that lets in any host on the
private network (`attr_allow_any_host=1`). Both are as the run used them. A later run should check every installed file
after its own install, and let only the servers' own hosts into the pool.

**A tool of the run: the ear keeper.** The serial console of each server is heard from outside and written to a file
beside the program of the rounds. The provider's console stopped sending after some minutes without saying so. So a
program on my own computer wrote one line a minute to the kernel's log of servers 2 and 3, "as-you-were ear kept" and 16
hex digits, looked for it in what was heard, and started a new login to a console that did not hear it. It wrote nothing
while a crash or a comeback ran, or less than 90 s after one. Its lines match no pattern that the judges, the scans or
tests/metal/clean.py look for. In real-1 it wrote such lines into the log of server 2's second Linux at 169 to 418 s of
it, about 12:20 to 12:24 UTC, while the round still read the cluster. <!-- not a result: the console of server 2 -->

**The files.** `real-1/` is the run, unpacked. `real-1.log` is what the test printed, and `real-1.txt` its first and last
line. `real-1-server-2-console.txt` and `real-1-server-3-console.txt` are what the two servers said on their serial
consoles from the crash on. The files were made clean with `tests/metal/clean.py take`, with a list of the servers' names
that stays private. `packets.pcap` is copied byte for byte: every address in it is one kept free for examples. After
that, `tests/metal/clean.py check` found no address, key or name. The cleaning was then done once more from the raw files
with tests/metal/clean.py as it is in this repository now, which takes private words that lie inside or over each other
out as one: every published file came out the same, byte for byte. The clean.py in `tests-ac50e5d06/` is the one that
ran.

**The tests.** The run's programs are those of ac50e5d06, a lab commit kept in my private repository. Its 55 test files
are in [`tests-ac50e5d06/`](tests-ac50e5d06/), and `grep -E '^[0-9a-f]{64}  tests/' ../plan-addendum-5.txt | sha256sum -c`
run in that folder checks them against the addendum. The run is judged and counted again with those programs, not with
the ones in this repository's own `tests/`, which are of another commit and do not read it:

```
python3 results/rented-cluster/tests-ac50e5d06/tests/rounds/cluster_judge.py results/rented-cluster/real-1
python3 results/rented-cluster/tests-ac50e5d06/tests/rounds/cluster_sum.py --check results/rented-cluster
```

The first ends with 1 and "NOT as planned", as the run did not pass. It prints the lines above, and of the two rounds of
server 3 that left no record, "missing or truncated meta.json". The second says "summary.txt: as the files of its runs
say". <!-- not a result: what the two commands print -->

CI does not run this judging again by itself. The command that does, for both folders, is
`python3 results/rented-cluster/raw.py again results/rented-cluster` and
`python3 results/rented-cluster-practices/raw.py again results/rented-cluster-practices`; it needs Go.
