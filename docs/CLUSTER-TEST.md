# Three servers crash at once <!-- not a result: a section title -->

Three servers run one virtax cluster, with eight machines on two of them. A caller outside talks to each machine over TCP. Then all three servers crash with one order. This page says what became of the machines, who decides about it, and how to do it again. <!-- not a result: the set-up of the test -->

With my build all machines went on, in each of six runs: three with the build 59704e324c85, and three before them with the build 00354d0e3820. With virtax alone none went on, in nine. The servers are virtual ones on one computer, and the crash is a panic of their Linux, not a loss of power.

**How long the callers waited.** With the newer build of the two, 59704e324c85, which is the one before the 100-round build, the silences are about twice as long as in the runs before it. A silence is the longest time without an answer that a caller saw on its one connection, and the middle value is the mean of the two in the middle.

| | With 59704e324c85 | With 00354d0e3820, before it |
| --- | --- | --- |
| The whole cluster crashes | 2.7 to 5.6 s, 3.3 in the middle | 1.4 to 2.3 s, 1.6 in the middle <!-- fact: three-59704e324-all-silent-s, cluster-ours-silent-s --> |
| One server alone crashes | 3.3 to 5.2 s, 3.8 in the middle | 1.3 to 2.4 s, 2.2 in the middle <!-- fact: three-59704e324-one-silent-s, one-of-three-ours-silent-s --> |
| The whole cluster crashes: it has a leader again | after 8.9 to 14.1 s | after 4.4 to 5.0 s <!-- fact: three-59704e324-all-leader-s, cluster-ours-leader-s --> |
| The computer under the servers | AMD EPYC 4345P with 8 cores, 4 of them for these runs | AMD EPYC 4245P with 6 cores, all of them for these runs |

**It seems to be the computer and not the build.** Both builds were run again on the computer of the newer build, twice each, and there the older build waited as long. These four runs are uncounted, so they point there and do not prove it. The numbers are the middle of the eight silences when the whole cluster crashed:

| On the computer of the later build | 59704e324c85 | 00354d0e3820 |
| --- | ---: | ---: |
| Pair 1, while other work was built beside it. Load 15.7 and 23.9 | 3.5 s | 3.5 s <!-- not a result: uncounted runs, results/two-builds --> |
| Pair 2, with nothing beside it. Load 1.8 in both | 3.0 s | 3.4 s <!-- not a result: uncounted runs, results/two-builds --> |

**Where the time goes.** The part that grew most is from the server's own drives to the network: 1.1 to 1.5 s there with both builds, and 0.33 to 0.44 s on the other computer. On a rented server, which is a real one, it took 583, 594 and 594 ms with the newer build. Most of it is the step that opens virtax's network again and loads its programs, which Linux checks as it takes them: 1.26 and 0.91 s in these virtual servers, seen in one run of the older build. On the rented server that step took 129 to 135 ms, and the longest one there is the loading of kernel modules (`docs/NUMBERS.md`). I have not measured how much of that is Linux's check, nor why it takes so much longer there. [`results/two-builds`](../results/two-builds/README.md) has the files and the steps. <!-- not a result: step times from the consoles, results/two-builds -->

The silences also grew from run to run on the same servers ([the numbers](../results/three-59704e324/README.md)).

## What runs where

| Server | What virtax runs on it | Memory in MiB |
| --- | --- | ---: |
| 1 | control node 1, and the ingress that all connections from outside come in by | 2048 |
| 2 | control node 2, and worker 2 with four machines | 5120 |
| 3 | control node 3, and worker 3 with four machines | 5120 |
| 4 | the shared pool (NVMe over TCP), `vx`, and nothing of the cluster. It stays up | 1536 |

They are virtual servers on one computer, each with two processors. virtax comes from its makers' own release and is installed by its own installer. The machines are made with `vx machine create`, with virtax's own guest kernel, and reached through `vx port`.

## What happens in one run

1. Eight machines are made. Each one gets a caller with two TCP connections: one that the caller opened, and one that the machine opened back to it.
2. Each machine has a round without a crash. If one of them is not well, nothing crashes and the run counts for nothing.
3. All eight callers ask and get answers without a pause. While they do, one order goes to all three servers: a planted panic of Linux. <!-- not a result: a step of the test -->
4. The callers go on asking on the same connections. When the servers are back, a new connection looks at each machine: is it the same start of it, are its confirmed writes on its disk, do its processors, its timers and its console work?
5. The three control nodes are asked what the cluster is made of, before the crash and at least 40 s after it. <!-- not a result: a setting of the test, GIVEN_UP in tests/rounds/cluster.py -->

Two programs in two languages judge each round from its files alone (`judge.py` and `recheck.go`, see [tests/rounds/README.md](../tests/rounds/README.md)). `cluster_judge.py` decides about the run: was it one crash, within one second, and did it meet a request, or a line that the machine had to send, on every machine? <!-- not a result: what the judge asks for -->

## With my build: what the crash does

On each of the three servers my build is installed, and a second Linux waits there. The machines, the crash, the callers and the judges are the ones described above. Three runs were made with the build 00354d0e3820 ([their order and its times](../results/cluster-ours/orders.txt)), and the same again with the build 59704e324c85, on another computer ([the list](../results/three-59704e324/orders.txt)). Both lists were written before the first of their runs began, and all runs of both are here. In each run one machine had been moved from the other worker before the crash, and one had been made from a point of another machine. <!-- not a result: how the runs were made -->

The control in the last column is the kind "Old" of the next section. It is the one in which plain virtax keeps most.

| What was looked at after the crash | Three runs with 59704e324c85 | Three runs with 00354d0e3820 | Three runs of plain virtax |
| --- | ---: | ---: | ---: |
| Machines that went on | 24 of 24 | 24 of 24 | 0 of 24 <!-- fact: three-59704e324-all-went-on, cluster-ours-went-on, cluster-plain-old-went-on --> |
| Writes confirmed until the panic was seen that were on the disk afterwards | 1,414 of 1,414 | 1,431 of 1,431 | 0 of 1,487 <!-- fact: three-59704e324-all-confirmed-before-on-disk, cluster-ours-confirmed-before-on-disk, cluster-plain-old-confirmed-before-on-disk --> |
| Those of them that were confirmed before the order to crash was given | 1,282 of 1,282 | 1,282 of 1,282 | 0 of 1,337 <!-- fact: three-59704e324-all-confirmed-before-order-on-disk, cluster-ours-confirmed-before-order-on-disk, cluster-plain-old-confirmed-before-order-on-disk --> |
| Machines with the old marker on their disk | 24 of 24 | 24 of 24 | 24 of 24 <!-- fact: three-59704e324-all-marker-kept, cluster-ours-marker-kept, cluster-plain-old-marker-kept --> |

The moment at which a server's Linux stops is not known to the millisecond. What is known is when the order to crash was given and when the panic was seen on the server's console, about 0.3 s later. So the table counts the writes until each of the two. A write that was confirmed between them came while the order was on its way. <!-- fact: three-59704e324-all-last-panic-s, cluster-ours-last-panic-s, cluster-plain-old-last-panic-s -->
From the first of these writes until the panic was seen it was 3.5 s at the longest. <!-- fact: three-59704e324-all-wrote-s, cluster-ours-wrote-s, cluster-plain-old-wrote-s -->
That plain virtax does not have them afterwards is its documented design. Its page on [disks](https://docs.virtax.dev/concepts/disks) says: "A worker that fails without warning loses what it hadn't pushed, at most 2 GiB per disk." <!-- not a result: a quote from virtax's page -->
What it had written about two minutes earlier, the marker, was on every disk. With my build the callers wrote on after the crash. With those writes it is 2,524 of 2,524 with the newer build, and 2,897 of 2,897 with the build before it. <!-- fact: three-59704e324-all-confirmed-on-disk, cluster-ours-confirmed-on-disk -->

"Went on" means: the same start of the machine, with the two secrets that were only in its memory, and an answer on both old connections. With the newer build a request of the caller was on its way to 18 of 24 machines when their server died, and to the other 6 of 24 a line that the machine itself had to send. With the build before it, that was so for 18 of 24 and 6 of 24. <!-- fact: three-59704e324-all-met-request, three-59704e324-all-met-guest-line, cluster-ours-met-request, cluster-ours-met-guest-line -->

The cluster came back by itself. It had a leader again 11.8 s after the order to crash with the newer build, and 5.0 s with the build before it (middle values). The table at the top names the two computers. <!-- fact: three-59704e324-all-leader-s, cluster-ours-leader-s -->
All three control nodes then named the same members, machines, disks, networks and ports as before. No server was called dead, no machine ran twice, and virtax called each of the eight machines "running". The last of the three panics came 0.3 s after the order each time. <!-- fact: three-59704e324-all-last-panic-s, cluster-ours-last-panic-s -->

One run more stands beside these six and is never added to them: [results/cluster-ours-22907e04d](../results/cluster-ours-22907e04d/summary.txt), with the build before 00354d0e3820. 8 of 8 machines went on there. <!-- fact: cluster-ours-22907e04d-went-on -->
While it ran, a fault was found in that build: a machine's monitor could get its order before it listened, and then the machine stayed down. That did not happen in this run, and both builds of the table have it repaired.

The runs are not alike in everything. With the newer build the machines were 68.2 s old when their servers crashed, with the build before it 64.3 s, and 141.9 s in the control (middle values). <!-- fact: three-59704e324-all-machine-age-s, cluster-ours-machine-age-s, cluster-plain-old-machine-age-s -->
The servers had been up for 95.1 s, 87.8 s, and 160.9 s in the control. <!-- fact: three-59704e324-all-server-up-s, cluster-ours-server-up-s, cluster-plain-old-server-up-s -->
The load of the computer under them, in the minute before the order, was 1.61, 1.17, and 0.59 in the control. The runs with the newer build had another computer than the others, and only half of its processors. <!-- fact: three-59704e324-all-load-before, cluster-ours-load-before, cluster-plain-old-load-before -->
Server 1 has 5,632 MiB of memory with my build and 2,048 in the control, and servers 2 and 3 have 8,704 and 5,120, because the second Linux and what it keeps need room of their own. Only the runs with my build had a moved machine and one made from a point. <!-- not a result: what tests/rounds/three.sh gives the servers -->
None of this can be why a machine of the control began anew. It was in the memory of a Linux that ended, and nothing was there to take it over, whatever its age and the size of that memory. Every one answered with another boot ID and without the secrets that were only in its memory, so 0 of 24 went on. <!-- fact: cluster-plain-old-went-on -->

The files: [three runs with the newer build](../results/three-59704e324/all/summary.txt) and [three with the build before it](../results/cluster-ours/summary.txt), each with the log of its run. The logs of the older three end with what the second Linux of each server wrote down of its own steps. <!-- not a result: where the files lie -->

## When one server crashes and the others stay up

This happens far more often than a crash of all three. Server 2 or server 3 crashes by itself, with its four machines. The two others stay up, and with them the four machines of the other worker. A caller asks each of those four on new connections during the whole time, one question after the other. Three runs with the newer build ([the list](../results/three-59704e324/orders.txt)), three with the build before it and one of plain virtax are recorded ([the order, and how the server was chosen](../results/one-of-three/orders.txt)). <!-- not a result: how the runs were made -->

| What was looked at | Three runs with 59704e324c85 | Three runs with 00354d0e3820 | One run of plain virtax |
| --- | ---: | ---: | ---: |
| Machines of the crashed server that went on | 12 of 12 | 12 of 12 | 0 of 4 <!-- fact: three-59704e324-one-went-on, one-of-three-ours-went-on, one-of-three-plain-went-on --> |
| Their writes confirmed until the panic was seen that were on the disk afterwards | 592 of 592 | 670 of 670 | 0 of 238 <!-- fact: three-59704e324-one-confirmed-before-on-disk, one-of-three-ours-confirmed-before-on-disk, one-of-three-plain-confirmed-before-on-disk --> |
| Those of them that were confirmed before the order to crash was given | 497 of 497 | 560 of 560 | 0 of 198 <!-- fact: three-59704e324-one-confirmed-before-order-on-disk, one-of-three-ours-confirmed-before-order-on-disk, one-of-three-plain-confirmed-before-order-on-disk --> |
| Machines of the other worker that went on | 12 of 12 | 12 of 12 | 4 of 4 <!-- fact: three-59704e324-one-beside-went-on, one-of-three-ours-beside-went-on, one-of-three-plain-beside-went-on --> |
| Questions to them that were answered | 2,098 of 2,098 | 2,095 of 2,095 | 705 of 705 <!-- fact: three-59704e324-one-beside-answered, one-of-three-ours-beside-answered, one-of-three-plain-beside-answered --> |
| The longest that one of these answers took | 128 ms | 135 ms | 80 ms <!-- fact: three-59704e324-one-beside-slowest-ms, one-of-three-ours-beside-slowest-ms, one-of-three-plain-beside-slowest-ms --> |
| Servers that virtax called dead | 0 | 0 | 0 <!-- fact: three-59704e324-one-called-dead, one-of-three-ours-called-dead, one-of-three-plain-called-dead --> |

That plain virtax does not have the writes afterwards is its documented design, as said above.

The four machines of plain virtax were started again from their disks. That took 15.0 s from the order to crash until a caller had the first answer (middle value). <!-- fact: one-of-three-plain-started-again-s -->
Do not read this as a time for real servers. The crashed one is a virtual server on which virtax's worker ran again after 8.1 s. <!-- fact: one-of-three-plain-worker-s -->
A real server often needs minutes to start. virtax calls a server dead after 30 s of silence. What becomes of its machines then is in the next section. <!-- not a result: virtax's own setting dead_after, and an estimate of a server's start -->

With the newer build virtax's worker ran again on the crashed server 10.1 s after the order in the middle, and after 10.7 s at the longest. With the build before it, these were 5.3 and 7.1 s. That is before virtax gives a server up. <!-- fact: three-59704e324-one-worker-s, one-of-three-ours-worker-s -->

Server 1 did not crash by itself in any run. It has no machines, but all connections from outside come in through it. <!-- not a result: what was not tried -->

## When a server dies in another way than a panic

After a panic the machines go on, as said above. When a processor hangs they go on too, but only where Linux' own alarm for that is on and ends the server with a panic. Without the alarm the server stands still, and its machines with it. After a hard reset and after a power cut of a virtual server the machines do not go on. They start again from their disks, and for the machines my build is no better there than virtax alone. Of the writes that they had confirmed it lost none in 60 power cuts of a virtual server, with the kept folder `/keep`: `results/disk-power`. <!-- fact: power-cuts-blocks-lost, power-cuts-blocks-confirmed -->

Server 3 died in each of these three ways, with its four machines, and the two others stayed up. The first two rows are one run with my build and one with virtax alone each, the third is two of each. So it shows what can happen, and not how often ([the lists, the files and what they do not show](../results/ways-to-die/README.md)). <!-- not a result: how the runs were made -->

| What happened to server 3 | Its machines that went on, my build | virtax alone | Longest time without an answer, my build | virtax alone |
| --- | ---: | ---: | ---: | ---: |
| A hard reset | 0 of 4 | 0 of 4 | 14.1 s | 13.4 s <!-- fact: ways-to-die-ours-reset-went-on, ways-to-die-plain-reset-went-on, ways-to-die-ours-reset-silent-s, ways-to-die-plain-reset-silent-s --> |
| Switched off in an instant, and on again later | 0 of 4 | 0 of 4 | 61.5 s | 59.1 s <!-- fact: ways-to-die-ours-off-went-on, ways-to-die-plain-off-went-on, ways-to-die-ours-off-silent-s, ways-to-die-plain-off-silent-s --> |
| One processor hangs, the alarm is on | 8 of 8 | 0 of 8 | 31.6 s | until somebody presses reset <!-- fact: ways-to-die-ours-hang-went-on, ways-to-die-plain-hang-went-on, ways-to-die-ours-hang-silent-s --> |

In all these runs the four machines on server 2 went on, and each question to them had its answer within 0.3 s. <!-- fact: ways-to-die-ours-reset-beside-silent-s, ways-to-die-ours-off-beside-silent-s, ways-to-die-ours-hang-beside-silent-s, ways-to-die-plain-reset-beside-silent-s, ways-to-die-plain-off-beside-silent-s, ways-to-die-plain-hang-beside-silent-s -->

**Reset and power.** The server was switched on again after 45 seconds, and virtax calls one dead after 30. Its machines waited for it all the same. The word "dead" stands at the server alone (`fn health` in `virtax/cluster/src/apply.rs`, line 1301), and a new machine is not put there (`virtax/cluster/src/apply/place.rs`, line 262). Nothing takes away the machines that it has. <!-- not a result: settings of the test and of virtax, and lines of its source -->
That is virtax's documented way. Its page on [a failed worker](https://docs.virtax.dev/setup/worker-failure) says: "Its machines can't be started on another worker, so you bring the worker back, and it starts its machines again." It names one exception, a machine that was being moved at that moment.

**The hang.** With my build nearly all of the time is Linux' own watchdog, which has to find the hang. Its alarm came 30.0 s after the hang at the latest, and what comes after that is a few seconds, as after a panic. It looks only every so often, so a hang can also last somewhat longer than mine did. <!-- fact: ways-to-die-ours-hang-alarm-s --> On a real server, with the build that I hand in, one connection heard nothing for 61,962 ms at the longest in [five hangs](../results/rented-12/README.md#what-a-client-felt). <!-- fact: rented-12-lockup-silent-every -->
With virtax alone Linux writes the hang into its log and stands still. Nothing starts that server again by itself. The test pressed reset after 121.7 s, as a person would do it at some time, and then its machines started again from their disks. How long that took is mostly my own hand, so it is not to be held against the time of my build. <!-- fact: ways-to-die-plain-hang-reset-by-hand-s -->

The test switched that alarm on in both (`kernel.nmi_watchdog=1`), because Linux leaves it off in a virtual server. On the real server where I looked, with Ubuntu 24.04 and before my installer ran, it was on, and `kernel.hardlockup_panic` was 0. Such a server notices the hang, writes it down and stands still. My installer sets the second one to 1. <!-- not a result: settings that were read, not measured -->

**Linux dies of a fault.** In the tests above I ordered the panic, or stopped the server from outside. In 28 more runs I planted a fault, and Linux died of it by itself. With my build the machines went on after a wrong write in the kernel, after memory that was used up and after a full stack. They did not after a triple fault, which restarts the computer without a word of Linux. The 100-round build also went on after an error of the processor, and it should not. [The table with virtax alone beside it](../results/planted-faults/README.md). <!-- not a result: the length of the list, the page has the numbers -->

## What a power cut leaves on the disks

On a server with the folder `/keep` that my installer sets up, what was confirmed to a machine is safer after a power cut too: a write is on the server's own drive before it is confirmed. In 60 cuts of a virtual server none of 58,182 confirmed blocks was lost. Without `/keep` my build lost some in all 11 cuts, and virtax alone in both of its two. <!-- fact: power-cuts-blocks-lost, power-cuts-blocks-confirmed, power-cuts-not-kept-that-lost, power-cuts-unchanged-that-lost -->
I made each cut by killing the virtual server. What its Linux had given to the drive by then stayed, so this is milder than a pulled plug ([how it was tried](../results/disk-power/README.md)). A harder test, on drives that forget all or part of what was not flushed, lost none of 328,119 confirmed blocks in 60 cuts ([how](../results/disk-forgets-2/README.md)). <!-- fact: forgets-2-blocks-lost, forgets-2-blocks-confirmed -->

## When one of the three has no second Linux

The crash was the same as at the top of this page, but on server 3 no second Linux was waiting. The two others went on, and with them 4 of 8 machines. Server 3 started in the usual way, and its four machines started again from their disks, the last of them after 29.8 s. <!-- fact: cluster-ours-one-normal-went-on, cluster-ours-one-normal-started-again-s -->
Of the writes that were confirmed until the panic was seen, 469 of 469 were on the disks afterwards, also on those of server 3. <!-- fact: cluster-ours-one-normal-confirmed-before-on-disk -->
My build writes each of them through to the server's own drive before it confirms it (`RWF_DSYNC` in `virtax/worker/storage/src/engine/store.rs`). So they came from that drive, and not from memory that was kept or from an earlier push to the pool.

This is one run, ordered before it began ([order](../results/cluster-ours-one-normal/orders.txt), [run](../results/cluster-ours-one-normal/summary.txt)).

## Plain virtax: what the crash does

This is the control. virtax v0.1.19 runs as its makers publish it, and nothing of mine is in it. There are three kinds of runs, with three crashes each: <!-- not a result: how the control is made -->

- **Old:** the machines are 141.9 s old when the servers crash. <!-- fact: cluster-plain-old-machine-age-s -->
- **Young:** they are 21.5 s old. <!-- fact: cluster-plain-young-machine-age-s -->
- **Young, written out early:** they are 21.4 s old, and Linux on the workers writes changed files out as soon as they are a second old. <!-- fact: cluster-plain-young-written-machine-age-s -->

The ages are middle values. In the first two kinds Linux writes changed files out after half a minute, as Ubuntu sets it (`vm.dirty_expire_centisecs`).

| Kind | Machines that went on | Old marker still on the machine's disk | Confirmed writes of the last session on it |
| --- | ---: | ---: | ---: |
| Old | 0 of 24 | 24 of 24 | 0 of 1,487 <!-- fact: cluster-plain-old-went-on, cluster-plain-old-marker-kept, cluster-plain-old-confirmed-on-disk --> |
| Young | 0 of 24 | 0 of 24 | 0 of 1,502 <!-- fact: cluster-plain-young-went-on, cluster-plain-young-marker-kept, cluster-plain-young-confirmed-on-disk --> |
| Young, written out early | 0 of 24 | 24 of 24 | 0 of 1,501 <!-- fact: cluster-plain-young-written-went-on, cluster-plain-young-written-marker-kept, cluster-plain-young-written-confirmed-on-disk --> |

No machine went on. Its memory was gone with the server, so each connection ended. The cluster came back by itself. In the second kind it had a leader again 8.1 s after the order to crash, and the callers found their machines started again from their disks after 14.8 s (middle values). <!-- fact: cluster-plain-young-leader-s, cluster-plain-young-started-again-s -->
The control nodes then named the same members, machines, disks, networks and ports as before, no server was called dead, and no machine ran twice. A minute after the crash `vx machine get` calls every one of them "running" and waiting for nothing. Nothing in that answer says that the machine began anew.

The last of the three panics came 0.3 s after the order each time. <!-- fact: cluster-plain-old-last-panic-s, cluster-plain-young-last-panic-s, cluster-plain-young-written-last-panic-s -->
In the first two kinds a request of the caller was on its way to 17 of 24 machines when their server died, in the third to 16 of 24. To the others it was a line that the machine itself had to send. <!-- fact: cluster-plain-old-met-request, cluster-plain-young-met-request, cluster-plain-young-written-met-request -->

All nine runs that were started for this table came to their crash.

The same three kinds were run before with virtax v0.1.18, ten runs of which nine came to their crash. They say the same: no machine went on, and the marker was lost in the second kind alone. They are set aside in [results/superseded/cluster-plain-0.1.18](../results/superseded/cluster-plain-0.1.18), because this repository has v0.1.19 now. Seven runs before those, in [results/superseded/cluster-files-full](../results/superseded/cluster-files-full), have a defect of the test in them. [results/superseded/README.md](../results/superseded/README.md) says for each folder why. Runs made while the test was being written are not kept.

The files: [old](../results/cluster-plain-old/summary.txt), [young](../results/cluster-plain-young/summary.txt), [young, written out early](../results/cluster-plain-young-written/summary.txt). Each `summary.txt` is made from the packed runs beside it, and `python3 tests/rounds/cluster_sum.py --check <folder>` makes it again and compares.

## Why some machines lose their marker too

Each machine writes a marker to its disk when it starts, and asks for it to be flushed.
After the servers' crash this marker was there in one kind of run and gone in another. <!-- fact: cluster-plain-old-marker-kept, cluster-plain-young-marker-kept -->

The table shows the cause of it. The servers were equally old in all three kinds. Between the first and the second only the age of the machines differs, and between the second and the third only the time after which Linux writes changed files out. virtax's storage server puts what a machine writes into a file on the server's drive. Linux holds the new bytes of a file in memory until that time is over. A marker that is older than that is on the drive when Linux dies. A younger one is not.

virtax says so itself. Its page on [writes and flushes](https://docs.virtax.dev/internals/storage#writes-and-flushes) has this about a flush: "It waits neither for the worker's own disk nor for the pool."

The first confirmed write of each caller's last session came 2.7 s before the panic was seen, or later. <!-- fact: cluster-plain-old-wrote-s, cluster-plain-young-wrote-s, cluster-plain-young-written-wrote-s -->
Nothing that a machine confirmed in that time was on its disk afterwards, in all three kinds. The third kind shows no more than this: a marker of about 20 seconds is on the drive when Linux writes early. <!-- not a result: the third row of the table --> It does not make a confirmed write safe.

## What this does not show

- The servers are virtual, on one computer. They have one kind of processor and one clock, and their network is inside that computer. No real server is in these runs.
- The crash is a panic planted by `sysrq`. It is not a loss of power: after that nothing is left in memory, and a machine starts from its disk with my build too, as shown above for one server. All three without power at once was not tried.
- The second Linux was loaded on all three servers before the crash. On a server without it, the machines have nothing that they could go on from: one run above tried it. <!-- not a result: a condition of the runs -->
- Each server crashed once since its last start. The builds of these rounds had to be restarted in the usual way before they were ready for another crash. A newer one makes itself ready ([how](DESIGN.md#whole-again)), and that was not tried with three servers. <!-- not a result: a limit of the test -->
- How the cluster is made ready again after all three crashed was tried once with the build 59704e324c85, and is not counted. All machines were moved to server 3 and server 2 was restarted, then all to server 2 and server 3 was restarted, then one machine went home and server 1 was restarted. Both machines that had been there at the crash ran on with the same start, and no confirmed line was missing. From the order to restart a server it took about 11 s until a second Linux waited there, and a move took 2.8 to 5.1 s. The files of this round are not in the repository. <!-- not a result: one try that is not counted -->
- The callers of my test cluster come in through one ingress node, server 1. A restart of that server ends their open connections. That was seen once, in the same round: they were reset 7.4 s after the order, the machines ran on, and new connections worked again after about 9 s. A cluster with more than one ingress node was not tried. <!-- not a result: one try that is not counted -->
- The panics on this page lie within one second. Crashes that are spread over up to a minute were tried on 28 December 2026, with an earlier build than the one that I hand in, `0c6fcfa0f832`, and on virtual servers too: [the three servers crash one after the other](https://github.com/StephenSook/as-you-were/blob/c09f947bfeb84ca2179f06043d5e32aa2d7140d6/results/cluster-spread/README.md). 29 of my 30 runs passed, and 232 of 240 machines count as gone on, because run 27 failed before its ninth machine was made. With virtax v0.1.19 alone 0 of 3 runs passed, and none of its 24 machines went on; 22 of those 24 rounds count. By [its plan](https://github.com/StephenSook/as-you-were/blob/c09f947bfeb84ca2179f06043d5e32aa2d7140d6/results/cluster-spread/orders.txt) a server can be hit while another one is still away. No server crashed a second time before it was back. <!-- not a result: its own page and raw files are on that branch -->
- No machine was on its way from one server to another when they crashed. The one that was moved had arrived before.
- Server 1, with the ingress and without machines, did not crash alone.
- Everything was made before the crash. That the cluster agrees again shows in its leader and in what all three control nodes name. That it takes something new afterwards was tried once, in the same uncounted round: `vx machine create --wait` came back after 3.1 s, before any server was restarted, and the new machine answered and went along on the same way. <!-- not a result: one try that is not counted -->
- The fourth server, with the pool, stays up. What happens when it crashes too was not tried.
- How the times grow with more machines or more servers was not measured.

## Run it

On Ubuntu with KVM that allows virtual servers inside virtual servers, as root, in a `git clone` of this repository. An unpacked archive is refused, because the judges want to know which commit a round is from. The four servers take 14 GiB of memory, 24 with my release, and 8 processors. <!-- not a result: what tests/rounds/three.sh gives them -->

```bash
apt-get update && apt-get install qemu-system-x86 qemu-utils jq curl xz-utils
```

```bash
tests/rounds/three.sh plain /tmp/three-1
```

The call makes the servers, starts the eight machines, crashes the three servers, judges, prints a line for each machine and stops the servers. The folder must not be there yet. With the servers already made, one run takes between four and five minutes. <!-- not a result: from the clock of the runs above --> The first call also makes the servers and loads Ubuntu's image, virtax's release and the machines' image. The servers stay in `~/.local/state/as-you-were-three` for the next call.

With my build, as in the three runs above:

```bash
tests/rounds/three.sh ours /tmp/ours-1 release --moved --point
```

`release` is my published build, which is loaded once. The servers for it lie in `~/.local/state/as-you-were-three-ours`, beside the plain ones.

The three kinds of plain virtax:

```bash
tests/rounds/three.sh plain /tmp/old-1 --create-at 0 --crash-at 150
tests/rounds/three.sh plain /tmp/young-1 --create-at 130 --wait 0 --crash-at 150
tests/rounds/three.sh plain /tmp/written-1 --create-at 130 --wait 0 --crash-at 150 --write-out
```

It ends with 0 when the run is as planned. For plain virtax that is a run in which every machine is lost, every round is whole and nothing else went wrong. With my build every machine has to go on. What each file in the folder means is in [tests/rounds/README.md](../tests/rounds/README.md). <!-- not a result: what the exit code means -->

The call asks `judge.py` alone. The second judge is written in Go. With Go on the computer, both of them read the same folder, and it ends with 0 only when they agree on every round and the run is as planned: <!-- not a result: what the script does -->

```bash
python3 tests/rounds/cluster_judge.py /tmp/three-1
```

`tests/qemu/clustertest.sh` tests the four servers alone, without machines: a second installation changes nothing, and a service that was stopped is seen. <!-- not a result: what that script tests -->
