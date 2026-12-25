# As You Were

When the Linux of a virtax server panics, the machines on it carry on where they were: same memory, same open connections, same confirmed writes.

We changed virtax v0.1.19 for that: a second Linux waits in memory of its own, takes over without a restart, and lets each machine go on from the memory that is still there.

[Try it](#try-it), [on a real server](#on-a-real-server), [how it works](#how-it-works), [limits](#limits), [numbers](docs/NUMBERS.md)

<!-- made by tests/pictures/draw.py -->

<picture>
<source media="(max-width: 640px)" srcset="docs/pictures/contrast-narrow.svg">
<img alt="The answers of one machine to a caller on another server. With virtax alone they stop at 162 when the server's Linux panics, and the connection is reset. With As You Were they stop at 642 for 2,130 ms, go on with 643 and rise to 1,506." src="docs/pictures/contrast.svg"> <!-- fact: rented-1-silence-r-1 -->
</picture>

<!-- end of what draw.py made -->

A Postgres transaction, open while the server under it panics:

```
    0.000  postgres=# BEGIN;
...
    0.001  postgres=# SELECT pg_backend_pid(), pg_current_xact_id(), pg_postmaster_start_time(), clock_timestamp();
    0.001   pg_backend_pid | pg_current_xact_id |   pg_postmaster_start_time    |        clock_timestamp        
    0.001  ----------------+--------------------+-------------------------------+-------------------------------
    0.001               58 |                766 | 2026-12-24 14:57:23.707056+00 | 2026-12-24 14:57:24.076413+00
...
    3.032  ---- its console: [   38.351742] Kernel panic - not syncing: sysrq triggered crash
    3.125  postgres=# SELECT pg_backend_pid(), pg_current_xact_id(), pg_postmaster_start_time(), clock_timestamp();
    6.067   pg_backend_pid | pg_current_xact_id |   pg_postmaster_start_time    |        clock_timestamp        
    6.067  ----------------+--------------------+-------------------------------+-------------------------------
    6.067               58 |                766 | 2026-12-24 14:57:23.707056+00 | 2026-12-24 14:57:30.139131+00
...
   11.610  postgres=# COMMIT;
   11.616  COMMIT
```

The process, 58, and the transaction, 766, are the same before and after. With virtax alone the connection was lost, and the transaction with it.

Postgres runs in a virtax machine on a virtual server. On the left are seconds since `BEGIN`. Our recorder added `postgres=#`, and dots stand for lines left out: [the whole session](results/stock/1-ours/1-panic-clients/psql.txt), [with virtax alone](results/stock/1-plain/1-panic-clients/psql.txt).

## On a real server

A rented server's Linux was made to panic while a caller on another server talked to a machine on it.

| | virtax v0.1.19 alone | with As You Were, build 35828c8be2ca |
| --- | ---: | ---: |
| Crashes after which the machine went on | 0 of 1 | 3 of 3 <!-- fact: rented-controls-1-went-on-metal-plain-35828c8b, rented-1-went-on-metal-35828c8b-35828c8b --> |
| Confirmed writes that were on the disk after the crash ([why the counts differ](docs/NUMBERS.md#the-writes-on-the-real-server)) | 0 of 155 | 1,849 of 1,849 <!-- fact: rented-controls-1-confirmed-before-on-disk-metal-plain-35828c8b, rented-1-confirmed-before-on-disk-metal-35828c8b-35828c8b --> |
| The open connection was silent for ([why the third is longer](results/rented-1/README.md)) | for good: a new start answered, and the caller stopped asking after 68 s | 2,130 ms, 2,155 ms and 3,405 ms <!-- not a result: rented-1-silence-r-1 to r-3, and one control --> |

The open connection was then asked for another 8.0 to 9.2 s. That does not show what comes later. <!-- fact: watched-rented-1-s -->

The plan of the three was public before them, and all three are shown. The [trials before](results/rented-1/README.md) do not count. After two controls [without a part of ours](results/rented-controls-1/README.md) the machine did not go on.

It was a server just started, with one small machine, and an ordered panic: no hang, no loss of power, no broken drive.

[Other pictures](docs/pictures/README.md) show the server's own console.

## How it works

![A second Linux takes over, the machines' memory stays, and their callers keep their connection.](docs/pictures/how.svg)

1. **Before.** The machines' memory lies in a region that this server's Linux does not use for itself. A second Linux waits in memory of its own.
2. **The panic.** Each processor writes down what only it knows of its machine. One jumps into the second Linux. No firmware runs, so what is in memory stays there.
3. **Silence.** Cards go on writing into memory after their Linux is dead. So the second one cuts each card off, or its own kernel has reset it. For two kinds of card it is [taken on trust](docs/LIMITS.md) that the reset stopped them. When a check of the server fails, no machine goes on, and the server restarts as usual.
4. **Back.** It puts network and storage back, and gives every machine a new monitor over its old memory. The machine goes on where it stood, and its callers' TCP sends again what got no answer.
5. **The rest.** The server's own system starts beside the running machines, and virtax's worker takes them back without a start.

[`docs/DESIGN.md`](docs/DESIGN.md) names the code of each step. [`docs/INSTALL.md`](docs/INSTALL.md) is for a server of your own.

## Built on virtax

virtax runs the machines, their disks, their network and the cluster. This is what we use of it and what we changed in it:

- **Kernel module**, changed: a machine's pages come from memory that is kept, and in a panic each processor writes down its machine's state ([`c/page.c`](virtax/worker/kernel/c/page.c), [`c/crash.c`](virtax/worker/kernel/c/crash.c)).
- **Machine monitor**, changed: it writes down each device as it changes, and a new monitor goes on from there ([`keep/record.rs`](virtax/worker/vmm/src/keep/record.rs), [`vm/mod.rs`](virtax/worker/vmm/src/vm/mod.rs)).
- **Storage server**, changed: with the folder `/keep`, a write is on the server's own drive before it is confirmed, and virtax's list of open disk requests outlives the crash ([`engine/store.rs`](virtax/worker/storage/src/engine/store.rs), [`vhost/inflight.rs`](virtax/worker/storage/src/vhost/inflight.rs)).
- **Network**, used and changed: `Network::tap` gives a machine its network card, and `Network::carry` takes its connections along in a move. After a crash the same two put both back ([`network.rs`](virtax/worker/network/src/network.rs), called in [`raise/net/src/taps.rs`](raise/net/src/taps.rs)).
- **Worker**, changed: it finds the machines that run already and takes them back without a start ([`work/raised.rs`](virtax/worker/bin/src/work/raised.rs)).
- **`vx`**, used to make, move and reach machines, and changed a little: `vx machine back --silent` refuses while the cluster still calls the machine's server alive ([`machine.rs`](virtax/cli/src/machine.rs)).

[`docs/VIRTAX-CALLS.md`](docs/VIRTAX-CALLS.md) goes through the calls and changes one by one, and says what breaks without each.

## Faults we found in virtax

What we build stands on virtax's storage, so we tested that part closely. We reported these three, each with a test that shows it. virtax's makers confirmed each one within hours. Thank you for that, and for the repairs.

| Report | What happens | State |
| --- | --- | --- |
| [2024](https://github.com/boxd-sh/virtax/issues/2024) | When small writes to one disk wait together for room in the pool, an older one can land on top of a newer one that was already answered. | Confirmed, and repaired in [#2035](https://github.com/boxd-sh/virtax/pull/2035). It comes with v0.1.21. |
| [2057](https://github.com/boxd-sh/virtax/issues/2057) | When the cluster misses that a disk was frozen, a write that is flushed after it reads as zeros once the storage server has started again. | Confirmed, and repaired on virtax's main branch in [#2060](https://github.com/boxd-sh/virtax/pull/2060). |
| [2069](https://github.com/boxd-sh/virtax/issues/2069) | When the pool fails both reads of a disk's checkpoints, the disk opens all the same, and most of its blocks read as zeros. | Confirmed. The repair is to come. |

We made them happen in tests and have not seen them on a server in use. This tree has a repair of its own for 2024.

## Afterwards, and on a day without a crash

- **After a crash the server runs on the second Linux until somebody restarts it.** The machines go on, but nothing waits behind them: `raise status` says NOT PROTECTED, and the server's own programs have less memory. That restart ends what the machines have in memory, as any restart does with virtax. So move them to another server first, or stop them.
- **On a day without a crash** the memory that is kept and the place of the second Linux are taken from the server for good. And with the folder `/keep` that our installer sets up, a write is confirmed only when it is on the server's own drive, so each one takes longer. `docs/LIMITS.md` has what we measured of both.

## The same on virtual servers

Everything from here on ran on virtual servers. The numbers of this page are from more than one build of ours: [`docs/NUMBERS.md`](docs/NUMBERS.md) names the build of each. <!-- not a result: a sentence on the setting -->

<!-- made by tests/rounds/arms.py readme -->

| When the server's Linux crashes                            | with virtax v0.1.19 alone | with As You Were, build 00354d0e3820 |
|------------------------------------------------------------|---------------------------|--------------------------------------|
| The open connection is                                     | reset                     | kept                                 |
| The machine                                                | starts anew               | goes on                              |
| A value that was only in its memory is                     | gone                      | kept                                 |
| Writes confirmed before the crash and on the disk after it | 0 of 117                  | 188 of 188                           <!-- fact: control-plain-confirmed-before-on-disk, vx-confirmed-before-on-disk-qemu-00354d0e-00354d0e --> |
| Longest silence on the open connection, in seconds         | for good                  | 1.9 to 2.6                           |
| Seconds until it answers a new connection                  | 12.7 to 13.5              | -                                    |
| Rounds counted                                             | 3                         | 5                                    |

With our build 35828c8be2ca the open sessions of psql, redis-cli and curl went on after 3 of 3 crashes, and with virtax alone after 0 of 3. <!-- fact: stock-went-on-plain, stock-went-on-ours -->

<!-- end of what arms.py made -->

Two programs measured the two columns, both from outside. [`docs/NUMBERS.md`](docs/NUMBERS.md) says what else the table leaves out.

- On the right the servers were newly installed and crashed once. Our test loaded the second Linux there, not the installer's own service.
- "Kept" means that the open connections answered for another 4.1 to 6.3 s after the machine was back. Then the round ended. <!-- fact: watched-vx-s -->
- The dash: the program on the right opens a new connection only when the old ones are done, so it does not show how soon one is answered.
- Before the five came 40 trial crashes while our programs were still being changed, and 9 of them did not pass, three with a fault that we had planted: [`results/vx/orders.txt`](results/vx/orders.txt). <!-- not a result: counts of results/vx/orders.txt -->

## Try it

On an x86-64 Linux computer with KVM:

```
git clone https://github.com/StephenSook/as-you-were.git && cd as-you-were && ./try
```

The build in the right column is not published yet. Until it is, `./try` runs the left column alone, steps 1 to 3 and the table.

1. `./try` names everything that this computer lacks, all at once, and asks before it repairs it.
2. It makes a virtual server with Linux 7.0 and virtax v0.1.19, exactly as its makers publish it. It starts a machine there, and a caller outside talks to it over one connection.
3. It makes the server's Linux panic, waits until it is up again, and shows what became of the machine.
4. It does the same on a second server, with our build of virtax and a second Linux in reserve.
5. It prints a table like the one above, counted from what has just run on your computer.

`./try ours` runs the half with our build alone, and `./try plain` the one without it.

It asks for 9.4 GB of free memory and 11 GB of disk, and `./try plain` for 5 GB and 8 GB. <!-- not a result: estimates, rounded up, see docs/LIMITS.md -->
Most of its time goes into making the server, which is done once. On a boxd machine the half with virtax alone took 393 seconds from nothing, with virtax v0.1.18 then. <!-- fact: try-from-nothing-3 -->

`./try check` counts the rounds of the table again from their raw files, also on a Mac or on Windows; for the right column it needs Linux and Go. `./try forget` takes the servers away again and says what it leaves. On a computer that cannot run it, `./try` prints how to rent one that can.

## A whole cluster crashes at once

Three virtual servers run one virtax cluster, with our build 00354d0e3820 and eight machines on two of them. The Linux of all three panics within one second, while a caller outside talks to every machine.

Without us, virtax's page on [a failed worker](https://docs.virtax.dev/setup/worker-failure) says what to do then: "Its machines can't be started on another worker, so you bring the worker back, and it starts its machines again." With As You Were they go on instead of starting again, when it was the server's Linux that crashed.

| After the crash | Three runs with As You Were | Three runs of virtax v0.1.19 alone |
| --- | ---: | ---: |
| Machines that went on where they were | 24 of 24 | 0 of 24 <!-- fact: cluster-ours-went-on, cluster-plain-old-went-on --> |
| Writes confirmed until the panic was seen that were on the disk afterwards | 1,431 of 1,431 | 0 of 1,487 <!-- fact: cluster-ours-confirmed-before-on-disk, cluster-plain-old-confirmed-before-on-disk --> |

That virtax alone loses writes there is its documented design. Its page on [disks](https://docs.virtax.dev/concepts/disks) says: "A worker that fails without warning loses what it hadn't pushed, at most 2 GiB per disk." <!-- not a result: a quote from virtax's page -->

When only one of the servers crashed, its machines went on too: 12 of 12, in three runs. The machines of the other server answered all the time, 2,095 of 2,095 questions, and virtax gave no server up. <!-- fact: one-of-three-ours-went-on, one-of-three-ours-beside-answered, one-of-three-ours-called-dead -->

A machine counts as gone on only if it was not started again, still has two secrets that were only in its memory, and answers on both connections that were open before the crash. Two programs in two languages judge that from the raw files of each run.

What this does not show:

- The servers are virtual ones on one computer. No real server is in these runs.
- The two kinds of runs were not alike in everything: with our build the servers had more memory and the machines were younger ([what differed](docs/CLUSTER-TEST.md)).
- The crash is a panic of the servers' Linux that we ordered with `sysrq`. After a hard reset or a power cut the machines start again from their disks, with our build as with virtax alone ([one run of each](results/ways-to-die/README.md)).
- A fourth server holds the shared storage and stays up.

On a server with the folder `/keep` that our installer sets up, what was confirmed to a machine is safer after a power cut too: a write is on the server's own drive before it is confirmed. In 60 cuts of a virtual server none of 58,182 confirmed blocks was lost. Without `/keep` our build lost some in all 11 cuts, and virtax alone in both of its two. A cut was made by killing the virtual server, which is milder than a pulled plug ([how it was tried](results/disk-power/README.md)). <!-- fact: power-cuts-blocks-lost, power-cuts-blocks-confirmed, power-cuts-not-kept-that-lost, power-cuts-unchanged-that-lost -->

`docs/CLUSTER-TEST.md` has every number, the other six runs of virtax alone, and the command. The files are in `results/cluster-ours`, `results/cluster-plain-old` and `results/one-of-three`.

## Without a computer of your own

1. Fork this repository on GitHub, and allow its workflows under **Actions**.
2. Choose **try** on the left, then **Run workflow**.
3. The page of the run ends with one line that says what came out: "./try ended with 0, both halves ran", or why there is no result. On a computer with a processor by Intel or with an AMD EPYC 7763 only the first half runs, and the page says why.

Ten such jobs, with virtax v0.1.18 alone, took between 4.2 and 13.3 minutes. <!-- fact: try-public-shortest, try-public-longest -->
With our build the machine carried on in 21 of 22 judged crashes on such computers, and its caller's connection with it. <!-- fact: ours-public-carried-on -->
One round was lost. The machine went on, but its caller's old connection gave its last answer 19.7 s after the crash. Why is not known. <!-- fact: ours-public-lost, ours-public-lost-silent-after -->
In 20 of 21 rounds that carried on we asked that connection only until 8.9 to 18.8 s after the crash, so a loss as late as this one would not have shown there. <!-- fact: ours-public-asked-shorter, ours-public-last-answer-shortest, ours-public-asked-shorter-longest -->
Eleven more rounds ended without a verdict. On an AMD EPYC 7763 no machine answered within a quarter of an hour in 3 of 10 rounds, and in 2 of 10 it fell silent before a crash was ordered. [`results/github-ours`](results/github-ours/README.md) lists all of them. <!-- fact: ours-public-not-judged, ours-public-7763-no-machine, ours-public-7763-silent-before -->
Until our build is published, a fork runs the half with virtax alone. The workflow needs no secret and no right but to read. That it runs in a fork was not tried.

## What is new

virtax is its makers' work. New here since 23 December 2026 is everything outside `virtax/`, and every change to `virtax/` after the import commit named in `docs/VIRTAX-IMPORT.md`. How it works is in `docs/DESIGN.md`, and who can read and change what in `docs/SECURITY.md`. What virtax would need so that more of this could live beside it is in [`docs/HOOKS.md`](docs/HOOKS.md).

While building this we found that an older write of a disk could land on top of a newer one that was answered already, and [reported it](https://github.com/boxd-sh/virtax/issues/2024). virtax [confirmed it](https://github.com/boxd-sh/virtax/issues/2024#issuecomment-8049487522) and repaired it in [#2035](https://github.com/boxd-sh/virtax/pull/2035). This tree has a repair of its own.

## Limits

`./try` was run on Ubuntu 24.04 with processors by AMD and Intel, not on another Linux. Our build keeps machines only on processors by AMD so far: on a computer with one by Intel, `./try` runs the half with virtax alone and says so. The machines carry on only when the server passes the checks of the second Linux, and their connections only when it can put the network back. Connections through virtax's own channel (`vx run`, `vx ssh`) and through `vx host` always end. The servers of `./try` are virtual computers: `docs/LIMITS.md` says what that leaves out, and gets a line with each part that comes in.
