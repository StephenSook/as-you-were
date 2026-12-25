# As You Were

When the Linux of a virtax server panics, the machines on it carry on where they were: same memory, same open connections, same confirmed writes. This repository builds that on virtax v0.1.19. What has to hold for it, and which connections end all the same, is under [Limits](#limits).

A Postgres transaction, open while the server under it panics:

```
    0.000  postgres=# BEGIN;
    0.000  BEGIN
    0.000  postgres=# INSERT INTO panic.writes VALUES (0);
    0.001  INSERT 0 1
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

`psql` and Postgres are the published ones, unchanged. Postgres runs in a virtax machine on a virtual server, and `psql` outside of it. The numbers on the left are seconds since `BEGIN`. `psql` prints no prompt to a program, so our recorder added `postgres=#`, and lines are left out at the dots. The whole session is [here](results/stock/1-ours/1-panic-clients/psql.txt), and the one with virtax alone [here](results/stock/1-plain/1-panic-clients/psql.txt).

## On a real server

The Linux of a rented server was made to panic, and a caller on another server talked to a machine on it all the time.

| | virtax v0.1.19 alone | with As You Were, build 35828c8be2ca |
| --- | ---: | ---: |
| Crashes after which the machine went on | 0 of 1 | 3 of 3 <!-- fact: rented-controls-1-went-on-metal-plain-35828c8b, rented-1-went-on-metal-35828c8b-35828c8b --> |
| Confirmed writes that were on the disk after the crash | 0 of 155 | 1,849 of 1,849 <!-- fact: rented-controls-1-confirmed-before-on-disk-metal-plain-35828c8b, rented-1-confirmed-before-on-disk-metal-35828c8b-35828c8b --> |
| The open connection was silent for | for good: a new start answered, and the caller stopped asking after 68 s | 2,130 ms, 2,155 ms and 3,405 ms <!-- not a result: the three are rented-1-silence-r-1 to r-3, the 68 s are of one control --> |

Our installer put it on that server and its own service loaded the second Linux. The plan of the three was public before the first one, and all three are shown. Before them came trials with older releases, and five with this one, two of them with a crash. None counts: [`results/rented-1`](results/rented-1/README.md) has them, with what went wrong. In two more controls we took one of our own parts away, and the machine did not go on: [`results/rented-controls-1`](results/rented-controls-1/README.md). <!-- not a result: counts of trials.txt and before.md -->

The 155 and the 1,849 writes say nothing about speed. The caller spoke first in our three rounds, and the machine in the one of virtax alone, as their seeds said, and the first kind has about four times as many writes. The two controls with a part of ours missing show the same: 617 writes where the caller spoke first, and 152 where the machine did. <!-- not a result: `first` and the counts of judged/rounds.jsonl in rented-1 and rented-controls-1 -->

One server, one kind of processor (AMD EPYC 4245P), one small machine, a server that had just been started, and a panic that was ordered: no hang, no loss of power, no broken drive.

The open connection was asked for another 8.0 to 9.2 s after the machine was back, and then the test ended. That does not show what comes later. <!-- fact: watched-rented-1-s -->

## How it works

The numbers in the picture are those of the list below it.

```mermaid
flowchart TB
    caller["Caller outside"]
    subgraph one["First Linux"]
        direction LR
        virtax["(1) virtax runs the machines"] --> panic["(2) panic: the processors are saved"]
    end
    memory["Memory that stays: the machines and their state"]
    subgraph two["Second Linux"]
        direction LR
        checks["(3) raise-first checks the server"] --> back["(4) raise-next brings storage and network"]
        back --> monitors["(5) new monitors: machines go on"] --> worker["(6) virtax's worker takes them back"]
    end
    caller <--> one
    one --> memory
    one -->|"jump"| two
    memory -->|"same memory"| two
    caller <-->|"same connection"| two
```

1. **Before.** The machines' memory lies in a region that this server's Linux does not use for itself. A second Linux is loaded into memory of its own and waits.
2. **The panic.** Each processor writes down what only it knows of its machine. All but the one that crashed go to sleep in memory that is kept, and that one jumps into the second Linux. No firmware runs and nothing restarts, so what is in memory stays there.
3. **Silence.** Cards go on writing into memory after their Linux is dead. So before it looks at anything, the second one cuts each card off from memory, or its own kernel has reset the card. That the reset stopped it is checked for three kinds of card and taken on trust for two ([`docs/LIMITS.md`](docs/LIMITS.md)). When one of its checks of the server fails, no machine goes on: it says why and restarts the server as usual. A machine that fails a check of its own is left out, and the others go on.
4. **Back.** It finds each machine's memory again, puts the network and the storage server back, and gives every machine a new monitor over the old memory.
5. **On.** The machine continues where it stood. Its clock has counted the pause, and its callers' TCP sends again what got no answer. When the network cannot be put back, the machine goes on without the connections that it had.
6. **The rest.** The server's own system starts beside the running machines, and virtax's worker takes them back without a start.

[`docs/DESIGN.md`](docs/DESIGN.md) names the code of each step, ten things that must hold, and for each of these the test that is red without it. [`docs/INSTALL.md`](docs/INSTALL.md) is for a server of your own.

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

With our build 35828c8be2ca, which is not the one in the table, the open sessions of psql, redis-cli and curl went on after 3 of 3 crashes; with virtax alone, in turns with those, after 0 of 3. <!-- fact: stock-went-on-plain, stock-went-on-ours -->

With virtax v0.1.18, which came before and is not counted above: connection reset, silent, machine starts anew, value gone; seconds until it answers a new connection: 19.6 to 269.4; rounds counted: 17.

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
