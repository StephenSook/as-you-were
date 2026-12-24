# Three servers crash at once

Three servers run one virtax cluster, with eight machines on two of them. A caller outside talks to each machine over TCP. Then all three servers crash with one order. This page says what became of the machines, who decides about it, and how to do it again.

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
3. All eight callers ask and get answers without a pause. While they do, one order goes to all three servers: a planted panic of Linux.
4. The callers go on asking on the same connections. When the servers are back, a new connection looks at each machine: is it the same start of it, are its confirmed writes on its disk, do its processors, its timers and its console work?
5. The three control nodes are asked what the cluster is made of, before the crash and at least 40 s after it. <!-- not a result: a setting of the test, GIVEN_UP in tests/rounds/cluster.py -->

Two programs in two languages judge each round from its files alone (`judge.py` and `recheck.go`, see [tests/rounds/README.md](../tests/rounds/README.md)). `cluster_judge.py` decides about the run: was it one crash, within one second, and did it meet a request on every machine? <!-- not a result: what the judge asks for -->

## Plain virtax: what a crash of all three does

This is the control. virtax v0.1.19 runs as its makers publish it, and nothing of ours is in it. Three crashes of each kind:

| Machines when the servers crash | Linux on the workers writes changed files out | Machines that went on | Old marker still on the machine's disk |
| --- | --- | ---: | ---: |
| 141.9 s old | after 30 s, as Ubuntu sets it <!-- not a result: the setting vm.dirty_expire_centisecs --> | 0 of 24 | 24 of 24 |
| 21.5 s old | after 30 s <!-- not a result: the same setting --> | 0 of 24 | 0 of 24 |
| 21.4 s old | after 1 s <!-- not a result: set for this kind --> | 0 of 24 | 24 of 24 |

The ages are middle values. No machine went on. Its memory was gone with the server, so each connection ended. The cluster came back by itself. In the second kind it had a leader again 8.1 s after the last panic, and the callers found their machines started again from their disks after 14.8 s (middle values). The control nodes then named the same members, machines, disks, networks and ports as before, no server was called dead, and no machine ran twice. A minute after the crash <!-- not a result: LOOKS in tests/rounds/cluster.py --> `vx machine get` calls every one of them "running" and waiting for nothing. Nothing in that answer says that the machine began anew.

The last of the three panics came 0.3 s after the first order each time. A request of the caller was on its way to 50 of the 72 machines when their server died, and to the other 22 a line that the machine itself had to send. <!-- not a result: added up from the three summaries: 17 + 17 + 16 and 7 + 7 + 8 -->

All nine runs that were started for this table came to their crash. <!-- not a result: the runs in the three folders -->

The same three kinds were run before with virtax v0.1.18, ten runs of which nine came to their crash. They say the same: no machine went on, and the marker was lost in the second kind alone. They are set aside in [results/superseded/cluster-plain-0.1.18](../results/superseded/cluster-plain-0.1.18), because this repository has v0.1.19 now. Seven runs before those, in [results/superseded/cluster-files-full](../results/superseded/cluster-files-full), have a defect of the test in them. [results/superseded/README.md](../results/superseded/README.md) says for each folder why. Runs made while the test was being written are not kept. <!-- not a result: the runs in those folders -->

The files: [old](../results/cluster-plain-old/summary.txt), [young](../results/cluster-plain-young/summary.txt), [young, written out early](../results/cluster-plain-young-written/summary.txt). Each `summary.txt` is made from the packed runs beside it, and `python3 tests/rounds/cluster_sum.py --check <folder>` makes it again and compares.

## Why some machines lose their marker too

Each machine writes a marker to its disk when it starts, and asks for it to be flushed. After a crash of all three servers this marker was there in one kind of run and gone in another.

The table shows the cause of it. The servers were equally old in all three kinds. Between the first and the second only the age of the machines differs, and between the second and the third only the time after which Linux writes changed files out. virtax's storage server puts what a machine writes into a file on the server's drive. Linux holds the new bytes of a file in memory until that time is over. A marker that is older than that is on the drive when Linux dies. A younger one is not.

This is what virtax says of itself. On its page about [writes and flushes](https://docs.virtax.dev/internals/storage#writes-and-flushes) a flush waits for the storage server and not for the server's drive.

Each caller's last session began about two seconds before the crash. <!-- not a result: "open" and "panic" in events.jsonl of each round --> Nothing that a machine confirmed in that time was on its disk afterwards, in all three kinds. The third kind shows no more than this: a marker of about 20 seconds is on the drive when Linux writes early. <!-- not a result: the third row of the table --> It does not make a confirmed write safe.

## What this does not show

- The servers are virtual, on one computer. They have one kind of processor and one clock, and their network is inside that computer.
- The fourth server, with the pool, stays up. What happens when it crashes too was not tried.
- All crashes here are one kind: a panic planted by `sysrq`.
- How the times grow with more machines or more servers was not measured.

## Run it

On Ubuntu with KVM that allows virtual servers inside virtual servers, as root. The four servers take 14 GiB of memory and 8 processors. <!-- not a result: what tests/qemu/cluster.sh gives them -->

```bash
apt-get install qemu-system-x86 qemu-utils jq curl xz-utils
```

```bash
tests/rounds/three.sh plain /tmp/three-1
```

The call makes the servers, starts the eight machines, crashes the three servers, judges, prints a line for each machine and stops the servers. The folder must not be there yet. With the servers already made, one run takes between four and five minutes. <!-- not a result: from the clock of the runs above --> The first call also makes the servers and loads Ubuntu's image, virtax's release and the machines' image. The servers stay in `~/.local/state/as-you-were-three` for the next call.

The three kinds of the table:

```bash
tests/rounds/three.sh plain /tmp/old-1 --create-at 0 --crash-at 150
tests/rounds/three.sh plain /tmp/young-1 --create-at 130 --wait 0 --crash-at 150
tests/rounds/three.sh plain /tmp/written-1 --create-at 130 --wait 0 --crash-at 150 --write-out
```

It ends with 0 when the run is as planned: for plain virtax that is a run in which every machine is lost, every round is whole and nothing else went wrong. What each file in the folder means is in [tests/rounds/README.md](../tests/rounds/README.md).

`tests/qemu/clustertest.sh` tests the four servers alone, without machines: a second installation changes nothing, and a service that was stopped is seen.
