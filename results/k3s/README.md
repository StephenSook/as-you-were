# The server under a small Kubernetes crashes, and Kubernetes sees nothing of it

K3s ran in two machines of one server, and the Linux of that server panicked. **With my build de53afe1b208 the open sessions of psql, redis-cli and curl went on in 3 of 3 rounds, and in 3 of 3 Kubernetes saw no change of a node or a pod. With virtax v0.1.19 alone: 0 of 3 and 0 of 3.** There Kubernetes got well by itself, but what was open or in memory was gone. The rounds were played on 26 December 2026, on virtual servers of one computer. <!-- fact: k3s-went-on-ours, k3s-went-on-plain, k3s-kubernetes-saw-nothing-ours, k3s-kubernetes-saw-nothing-plain -->

What is hard here is not that a node is Ready. It was Ready in time with virtax alone, too: this Kubernetes waits 50 s for a silent node, and a pause of a few seconds is far below that. What is hard is this. psql had a transaction open, by way of the other node, and committed it after the crash. Redis had its counter in memory alone and went on with the next number. Each container is the same one as before, with 0 restarts, and each node is in the Linux that it had. <!-- not a result: a setting of Kubernetes, kept in settings.json of each round, and what is asked of each -->

| After the crash of the server | With my build | With virtax v0.1.19 alone |
|---|---|---|
| Kubernetes | nothing of it was started again | got well by itself: its last container was started 28 to 31 s after the order to crash <!-- not a result: read from kube.jsonl of each round, on a busy computer --> |
| Nodes still in the Linux that they had | both, in 3 of 3 rounds | none, in 3 of 3 rounds <!-- not a result: the column nodes of again.txt, counted --> |
| Containers that are still the same ones | all three, with 0 restarts | none, each was started again once |
| The open sessions of psql, redis-cli and curl | went on. The longest wait for an answer was 2,929 ms <!-- fact: k3s-wait-curl --> | ended |
| The transaction that psql had open | committed after the crash | gone |
| The counter of Redis, in memory alone | went on with the next number | gone |
| A row that Postgres had committed a minute before the clients began | there | there in 3 of 3 rounds <!-- not a result: the column old row of again.txt, counted --> |
| The rows that Postgres committed in the last seconds before the crash | there | gone, and that is how virtax is meant to work, see below |

- **Why the last rows are gone with virtax alone.** Its page on [writes and flushes](https://docs.virtax.dev/internals/storage#writes-and-flushes) says of a flush: "It waits neither for the worker's own disk nor for the pool." This is how virtax is meant to work, not a defect. With my build the machines went on, so the rows were there for the next question. Whether they were on the server's drives by then is not asked here.
- **What Kubernetes was asked.** For its nodes, pods, events and leases before the crash, as soon as the clients had answers again, and 75 s after that. Two more requests stay open over the crash, one for the nodes and one for the pods, and in them Kubernetes tells of each change. With my build no line of them had a node or a pod that was not Ready. That is only told: a request that is cut off is silent too. <!-- not a result: how long k3s.py waits before the last look -->
- **What counts.** The boot of each node, and of each container its ID, its start and its number of restarts have to be those from before the crash. So has the time that Kubernetes gives for the last change of Ready. And each node has to renew its lease after the crash, which it does about every 10 s. <!-- not a result: how often a node of this Kubernetes does so -->
- **What curl does.** It downloads nothing. It holds one connection to Redis open (`telnet://`) and sends a numbered PING over it.
- **`ApplyManifestFailed` is no trace of the crash.** K3s warns so of its file `gateway-api-crd.yaml`, before the crash too.

## How the rounds were made

- Node `one` is server and agent, node `two` is an agent. Postgres is a pod on `one` with its data on the disk of that node, and Redis is a pod on `two`. Each client reaches its pod by way of the other node, so a session needs both machines and the network between their pods.
- Before the clients begin, both machines write everything to their disks, and nothing is asked for a minute. That is the same for both builds. A Kubernetes that was made a moment ago has files that are on no disk yet. With virtax alone it did not get up again from that in a trial, and that was my test and not virtax.
- K3s's own controller of network policies is off (`--disable-network-policy`). With the guest kernel used here it does not start.
- Each round fetched K3s, Postgres and Redis anew, by the digests in [`orders.txt`](orders.txt). Nothing of them is in this repository.

## The pause, round by round

| Round of mine | psql waited, ms | redis-cli | curl | the worker is told | the drives are there | the storage server is started | the network is there | the last machine goes on | the computer's free memory, MiB | available, MiB |
|---|---|---|---|---|---|---|---|---|---|---|
| 1-ours | 2,903 | 2,922 | 2,835 | 1,126 | 1,289 | 1,315 | 2,693 | 2,706 | 20,457 | 41,048 <!-- not a result: read from again.txt and the round's log --> |
| 2-ours | 2,820 | 2,772 | 2,884 | 1,073 | 1,324 | 1,396 | 2,606 | 2,618 | 24,293 | 41,425 <!-- not a result: read from again.txt and the round's log --> |
| 3-ours | 2,910 | 2,910 | 2,929 | 1,223 | 1,343 | 1,372 | 2,709 | 2,725 | 24,958 | 41,227 <!-- not a result: read from again.txt and the round's log --> |

Each server was made anew for its round and crashed once, so each of these crashes is the first one of its server. The steps are those that `raise-next`, my program in the second Linux, wrote on the server's console, in ms since the crash. The memory is that of the computer under the virtual servers, less than two seconds before the order to crash. These times are no measurement, because other work ran beside them, and no round fails because its pause is long, as long as the answer comes within 120 s.

**I don't know why these three pauses took 2.8 to 2.9 s.** Some other crashes with the same build were over sooner, and some were not. In [three rounds with a machine of three disks](../three-disks/README.md) the first crash of a virtual server took 2.7 to 2.9 s, and the second and the third one of the same server 1.6 to 1.7 s. In [four crashes that are not counted](../first-crash/README.md) two were the first one of their server, and these took 2.0 and 2.1 s. <!-- not a result: read from the files of those folders -->

On the real server the open connection was silent for 1,931, 2,029 and 2,019 ms in [one series](../rented-2/README.md) and for 2,130, 2,155 and 3,405 ms in [an earlier one](../rented-1/README.md), with earlier builds and without Kubernetes. <!-- fact: rented-2-silence-b-1, rented-2-silence-b-2, rented-2-silence-b-3, rented-1-silence-r-1, rented-1-silence-r-2, rented-1-silence-r-3 -->

## The plan was public before the first round

[`orders.txt`](https://github.com/StephenSook/as-you-were/blob/5735666e2394da51080d9513cd9befdfbeda0b71/results/k3s/orders.txt) says which rounds there are, with which build, in which order, what counts, and what I expect. What came is what it expects. Each round was played once. Whatever had come out, the build that I hand in would have stayed as it is: these rounds are evidence and changed nothing in it.

## Who counts

Two programs of [`tests/rounds`](../../tests/rounds/README.md) decide: `k3s_judge.py` for Kubernetes and `stock_judge.py` for the open sessions. A [third program](../../tests/k3s-count/README.md) was written from the raw files of trials, without a look at those two. Of the crashes with my build it says WENT ON in 3 of 3, of those with virtax alone STARTED AGAIN in 3 of 3. It never differs from the two. All its words are in [`third-count.txt`](third-count.txt).

To count again, with no server:

```text
python3 tests/rounds/k3s_judge.py results/k3s --check
python3 tests/k3s-count/given.py results/k3s/[0-9]* <new folder>
python3 tests/k3s-count/count.py <new folder>/*
```

## What is in no number

Ten trials came before the list, and it names each of them with what it gave. Two were crashes of mine: trial-3 with build 59704e324, and trial-10 with the build and the tests of these rounds. Four were crashes of virtax v0.1.19 alone (trial-4, trial-6, trial-7 and trial-9). The other four ended before any crash, by faults of the test.

## What this does not show

- A real server. A Kubernetes whose nodes are on several servers. Much work, or many pods.
- Network policies of Kubernetes, because their controller is off.
- A Kubernetes that has run for long. These were a few minutes old.
