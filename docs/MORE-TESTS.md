# More tests

What stands here was played mostly with earlier builds, and each part names its own. [The front page](../README.md) has the tests of the build that I hand in and of the one right before it. A "judged" machine or round is one that my two counting programs looked at.

**What a panic costs today.** virtax's page on [a failed worker](https://docs.virtax.dev/setup/worker-failure) says: "Its machines can't be started on another worker, so you bring the worker back, and it starts its machines again." They start from their disks. What was only in memory is gone, and their callers' connections break. With my changes, in one Postgres test, an open [transaction](../results/rented-commit-1/README.md) committed after such a panic. <!-- fact: rented-commit-1-went-on -->

## The tests

**Kubernetes.** virtax plans apps such as ["managed databases, managed Kubernetes and AI sandboxes"](https://github.com/boxd-sh/virtax/blob/v0.1.21/README.md?plain=1#L245). I ran a small Kubernetes (K3s) in two machines of one virtual server and crashed the server's Linux. In [3 of 3 rounds](../results/k3s/README.md) the open sessions of `psql`, `redis-cli` and `curl` went on, no container was started again, and Kubernetes saw no change of a node or a pod. <!-- fact: k3s-went-on-ours, k3s-kubernetes-saw-nothing-ours -->
With virtax alone it was 0 of 3. Kubernetes got well by itself in about half a minute, but every container was started again, and what was open or in memory was gone. <!-- fact: k3s-went-on-plain, k3s-kubernetes-saw-nothing-plain -->

**A database's COMMIT.** Postgres answered COMMIT, and that answer itself crashed a virtual server's Linux. With the 100-round build, in [20 of 20 rounds](../results/commit/README.md) the same connection still had the row, the transaction that was open during the crash could be committed, and the row was there when the server started from its drive alone. <!-- fact: commit-ours-connection, commit-ours-open-one, commit-ours-drive -->
With virtax alone it was 0 of 5 for all three: the machine starts anew, and by [design](https://docs.virtax.dev/internals/storage#writes-and-flushes) a confirmed write can still be in the server's memory. <!-- fact: commit-plain-connection, commit-plain-open-one, commit-plain-drive -->
With the build that I hand in I recorded [such a COMMIT for the film](../results/film-take/README.md), on a real server. It was sent 1.09 s after the order to crash and answered 2.25 s later, on the same connection and in the same transaction. Two crashes came, it went on in both, and they are not counted. <!-- not a result: two takes, on their own page -->

**Virtual cluster.** When all three nodes panicked within one second, 24 of 24 machines went on with the build `59704e324c85`, and all three control nodes then [named the same cluster](CLUSTER-TEST.md#with-my-build-what-the-crash-does) as before. With virtax alone, 0 of 24 did. The fourth server, with shared storage, stayed up. [The controls ran on another computer](TESTS.md#a-cluster-of-three). <!-- fact: three-59704e324-all-went-on, cluster-plain-old-went-on -->

**virtax's own tests.** They kept running through five crashes of the server under them, and all 4,703 passed. I played that twice, on a virtual server: [4,703 of 4,703 both times](../results/virtax-suite/README.md). By its plan the first pair did not pass: one test failed in the run with no crash, so the two runs were not the same ([the page](../results/virtax-suite/README.md#the-test-that-failed-with-no-panic)). In a second try they were. <!-- not a result: counted on its own page -->

**A hundred crashes in a row.** In [that series](../results/hundred/README.md) ([what it is](EARLIER-BUILDS.md#on-virtual-servers)), with both servers on one computer, the machine was silent for 3.057 s at the longest. <!-- fact: hundred-listens-silent-s -->

<picture>
<source media="(max-width: 640px)" srcset="pictures/hundred-strip-narrow.svg">
<img alt="Two bars for each of 100 crashes, one for the connection that asks and one for the one that only listens: how long no line came. The longest are at crash 2, with 2.937 s and 3.057 s. Both connections stayed open." src="pictures/hundred-strip.svg"> <!-- fact: hundred-held, hundred-asks-silent-s, hundred-listens-silent-s -->
</picture>

I crashed the **rented server** four times with [eight machines at once](../results/rented-traps-1/README.md). Across those runs 32 of 32 machines resumed. In the three without a planted fault, 24 of 24 also caught every hardware breakpoint. <!-- fact: rented-traps-1-went-on, rented-traps-1-whole -->
With a later build, [one more such crash](../results/rented-traps-2/README.md): 8 of 8 resumed and caught every one. <!-- fact: rented-traps-2-went-on, rented-traps-2-whole -->

[Test tables and controls](TESTS.md) | [Builds and raw files](NUMBERS.md) | [Power cuts on virtual servers](../results/disk-forgets-2/README.md) | [All pictures](pictures/README.md)

## Beside the other ways to go on

**No spare server for the recovery itself, and no copy.** The machine's memory stays where it is. There is no second copy of it, and no other server has to stand by. [Remus](https://www.usenix.org/conference/nsdi-08/remus-high-availability-asynchronous-virtual-machine-replication) (2008) keeps a copy up to date on a second server, and that survives even the loss of the first one. But it holds back what a machine sends until the copy has caught up, so every answer waits, crash or not. [COLO](https://doi.org/10.1145/2523616.2523630) (2013) runs a second copy on the same requests. That survives it too, and takes a second machine's memory and processors. As You Were needs the same server, with its power on. To keep the machine through the restart that comes later, you need a [second server](LIMITS.md#what-to-know-first). Without one, virtax's own hibernation [can keep it](LIMITS.md#what-to-know-first).

**Beside a database's own standby.** A database can keep a synchronous standby of itself on a second server, as [PostgreSQL does](https://www.postgresql.org/docs/current/warm-standby.html#SYNCHRONOUS-REPLICATION): each commit waits until both have it on their disks. So what it confirmed is there also when the first server never comes back, and with my build [it is not](../README.md#limits). It covers that one database and nothing else, and at a takeover another process goes on, to which the clients have to connect anew. My build keeps a [protected machine](LIMITS.md#clocks-disks-consoles-and-network-cards-of-a-machine) as it runs, with all that is in it and [its open connections](../results/commit/README.md), but for [those that the limits name](LIMITS.md#network-after-a-crash).

**Three ways to go on.** virtax can also save a machine at one instant, a point, and start a new machine from the last one on another server.

| After the panic | The machine's memory | Its open connection | What it did since the last point |
| --- | --- | --- | --- |
| [virtax alone](../results/rented-controls-2/README.md) | Gone. It went on in 0 of 3 crashes and started again from its disk <!-- fact: rented-controls-2-went-on-metal-plain-59704e32 --> | Lost | No point was made. Of the writes confirmed in the last seconds, 0 of 1,044 were on its disk <!-- fact: rented-controls-2-confirmed-before-on-disk-metal-plain-59704e32 --> |
| [The last point](../results/points/README.md), one made every 10 s <!-- not a result: a setting of the test --> | As it was at the point, in a new machine, in 3 of 3 rounds <!-- fact: points-again-10s-list-went-on --> | Reset. It went on in 0 of 3 rounds <!-- fact: points-again-10s-list-connection-went-on --> | Gone: up to 505 answers that callers had, and up to 174 synced lines <!-- fact: points-again-10s-list-answers-gone, points-again-10s-list-writes-gone --> |
| [My build](../results/points/README.md), without points | As it was at the panic, in 2 of 2 rounds and 1 of 1 <!-- fact: points-rounds-ours-went-on, points-again-ours-went-on --> | Went on in 2 of 2 rounds and 1 of 1 <!-- fact: points-rounds-ours-connection-went-on, points-again-ours-connection-went-on --> | Nothing gone: 0 answers and 0 lines <!-- fact: points-rounds-ours-answers-gone, points-rounds-ours-writes-gone, points-again-ours-answers-gone, points-again-ours-writes-gone --> |

The first row is from the rented server, the other two from virtual ones, the points with v0.1.21. There the synced lines that the new machine lacked were still on the first one's disk. <!-- not a result: where each row is from -->

A third round with my build [broke off](../results/points/README.md) before its crash, so it is in no number.

One way is not in this table: a point with a log of what came into the machine after it, which is played again at the takeover. I did not try that way, so I say nothing of what it loses or costs.

## How it was tested

I published the [plan](../results/rented-2/before.md) before the first panic of [the comparison on the real server](EARLIER-BUILDS.md#on-a-real-server), and show all eight runs: three with my build, three with virtax alone, and two with a part of mine left out. One control was [started twice](../results/rented-controls-2/README.md), because my own script stopped its first start before the order to crash. Two counting programs of mine, one in Python and one in Go, agreed on which machines resumed.

I left out the kept disk once and the processor record once. `raise status` warned me before both panics. The machine resumed in [0 of 2 controls](../results/rented-controls-2/README.md). <!-- fact: rented-controls-2-went-on-metal-59704e32-59704e32 -->

I planted 50 kinds of faults. In 26 of them a check missed one at least once, and [the table](PLANTED.md) begins with those. <!-- not a result: the rows of that table, held to it by tests/rounds/test_planted_faults.py -->

### Without this part, this happens

Each time one part was left out, or a fault was planted that this part is there for. Then the server's Linux was crashed. All rows but the one of the interrupts are of earlier builds. The first is from a rented server, the others from virtual ones.

| Without | What happened | With it |
| --- | --- | --- |
| The kept disk, or the record of the processors | `raise status` said no before the crash. The machine went on in [0 of 2](../results/rented-controls-2/README.md) <!-- fact: rented-controls-2-went-on-metal-59704e32-59704e32 --> | 3 of 3 <!-- fact: rented-2-went-on-metal-59704e32-59704e32 --> |
| The second Linux | The machine [started anew](../results/hundred/README.md), in the one crash <!-- not a result: one crash before the series --> | It went on after 100 of 100 <!-- fact: hundred-held --> |
| The list of the network's state | The machine went on, and one of its two connections [was lost](../results/hundred/README.md), in the one crash <!-- not a result: one crash before the series --> | Both went on after 100 of 100 <!-- fact: hundred-held --> |
| The check for a processor that stops late | The machine [went on as if all were well](../results/late-stop/README.md) in 4 of 4, and in one its own Linux broke <!-- not a result: uncounted rounds, the tables of that page --> | Refused in 8 of 8, as it must be. In one of them an older check had the reason <!-- not a result: uncounted rounds, the tables of that page --> |
| The list of the open disk writes | Requests stayed without an answer in [1 of 4](../results/disk-list-thrown-away/verdicts), then in [8 of 10](../results/disk-list-thrown-away-2/verdicts), and in [8 of 10](../results/disk-kept-59704e324/README.md) with a later build. When none was open, nothing showed <!-- not a result: controls, the last line of each file "verdicts" --> | Nothing lost, unanswered or written twice in 22 of 22 rounds, 10 of them such storms of writes <!-- not a result: the table of that page --> |
| The end of an interrupt that was left, with two of them planted | The machine went on after [0 of 5](../results/left-interrupt/README.md) <!-- fact: left-interrupt-planted-without-went-on --> | 15 of 15, with the build that I hand in <!-- fact: left-interrupt-planted-went-on --> |
| The worker's check whose memory a region holds, after ordinary restarts | Right in [1 of 3](../results/restarted/README.md) with only this check taken out of `35828c8be2ca`, and in 0 of 3 with a build from before it <!-- not a result: uncounted rounds, their files are in that folder --> | 3 of 3 <!-- not a result: uncounted rounds, their files are in that folder --> |

[Plan and second count](TESTS.md#how-i-counted-the-crashes) | [A lost connection](EARLIER-BUILDS.md#on-virtual-servers) | [Evidence for the main claims](../CLAIMS.md)
