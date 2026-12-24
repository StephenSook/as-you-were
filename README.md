# As You Were

When a virtax server crashes, the machines on it carry on where they were: same memory, same open connections, same confirmed writes. This repository builds that on virtax v0.1.19.

A Postgres transaction, open while the server under it panics:

```
    0.000  postgres=# BEGIN;
    0.000  BEGIN
    0.000  postgres=# INSERT INTO panic.writes VALUES (0);
    0.001  INSERT 0 1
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

`psql` and Postgres are the published ones, unchanged. Postgres runs in a virtax machine on a virtual server, and `psql` outside of it. The numbers on the left are seconds since `BEGIN`. The process and the transaction are the ones from before the panic. With virtax alone the connection broke at the panic, and the transaction was gone. Both sessions are in [`results/stock`](results/stock) from the first line to the last; here, lines are left out at the dots.

## On a real server

The Linux of a rented server was made to panic, and a caller on another server talked to a machine on it all the time.

| | virtax v0.1.19 alone | with As You Were, build 35828c8be2ca |
| --- | ---: | ---: |
| Crashes after which the machine went on | 0 of 1 | 3 of 3 <!-- fact: rented-controls-1-went-on-metal-plain-35828c8b, rented-1-went-on-metal-35828c8b-35828c8b --> |
| Writes confirmed before the crash and on the disk after it | 0 of 155 | 1,849 of 1,849 <!-- fact: rented-controls-1-confirmed-before-on-disk-metal-plain-35828c8b, rented-1-confirmed-before-on-disk-metal-35828c8b-35828c8b --> |
| The caller heard nothing for | 68 s, then a new start | 2,130 ms, 2,155 ms and 3,405 ms <!-- not a result: the three are rented-1-silence-r-1 to r-3, the 68 s are of one control --> |

Our installer put it on that server and its own service loaded the second Linux. The plan of the three was public before the first one, and all three are shown. Before them came five trials with this release, two of them with a crash, and none counts: [`results/rented-1`](results/rented-1/README.md) has them, with what went wrong. In two more controls we took one of our own parts away, and the machine did not go on: [`results/rented-controls-1`](results/rented-controls-1/README.md). <!-- not a result: counts of trials.txt and before.md -->

One server, one kind of processor (AMD EPYC 4245P), one small machine, and a panic that was ordered: no hang, no loss of power, no broken drive.

## How it works

1. **Before.** The machines' memory lies in a region that this server's Linux does not use for itself. A second Linux is loaded into memory of its own and waits.
2. **The panic.** Each processor writes down what only it knows of its machine. All but the one that crashed go to sleep in memory that is kept, and that one jumps into the second Linux. No firmware and no restart, so the memory stays as it is.
3. **Silence.** Cards go on writing into memory after their Linux is dead. So the second one stops them before it looks at anything. When it is not sure of a card, or of anything else, no machine goes on: it says why and restarts the server as usual.
4. **Back.** It finds each machine's memory again, puts the network and the storage server back, and gives every machine a new monitor over the old memory.
5. **On.** The machine continues where it stood. Its clock has counted the pause, and its callers' TCP sends again what got no answer.
6. **The rest.** The server's own system starts beside the running machines, and virtax's worker takes them back without a start.

[`docs/DESIGN.md`](docs/DESIGN.md) names the code of each step and the test that turns red without it. [`docs/INSTALL.md`](docs/INSTALL.md) is for a server of your own.

## The same on virtual servers

Everything below ran on virtual servers, where anybody can repeat it. <!-- not a result: a sentence on the setting -->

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

What the table leaves out:

- Both columns are virtual servers with processors by AMD, and the crash is a panic of the server's Linux.
- Two programs measured them, both from outside and over connections through `vx port`. The left one had one machine on the server, the right one twelve.
- The judges look at one machine of the twelve. The other eleven went on too, but only a simple listener heard them.
- The writes are the ones that the machine had confirmed to the caller when the panic was seen on the server's console. The program on the left writes nothing to a disk, so its cell comes from three other crashes of virtax v0.1.19 alone, made and judged by the programs on the right: `results/witness-checks`. That virtax alone loses such writes is its documented design. <!-- fact: control-plain-confirmed-before-on-disk, vx-confirmed-before-on-disk-qemu-00354d0e-00354d0e -->
- On the right the servers were newly installed and crashed once. Our test loaded the second Linux there, from the parts that the installer brings, and not the installer's own service.
- The dash: the program on the right opens a new connection only when the old ones are done, so it does not show how soon one is answered.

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
On a boxd machine its steps took 393 seconds together, from nothing. <!-- fact: try-from-nothing-3 -->
That was the half with virtax alone. The half with our build was not tried there yet.
Most of that is making the server, which is done once; after that a round takes about a minute. `time.txt` in `results/try-boxd-3` says of which commit that is, `screen.txt` shows each step.

`./try check` counts the rounds of the table again from their raw files in `results/`, also on a Mac or on Windows; for the right column it needs Linux and Go. The round `results/plain-0.1.19-calm`, without a crash, kept all three: so it is the crash that takes them. The line on v0.1.18 says silent where the old connection got neither an answer nor a reset for two minutes or longer, although the new Linux had answered a new one.

`./try forget` takes the servers away again. It leaves the packages that it installed, your membership in the group `kvm` and the files that it loaded: it says where those are, and which two commands take the others back. On a computer that cannot do it, `./try` prints how to rent one that can.

## A whole cluster crashes at once

Three virtual servers run one virtax cluster, with eight machines on two of them. The Linux of all three panics within one second, while a caller outside talks to every machine.

Without us, virtax's page on [a failed worker](https://docs.virtax.dev/setup/worker-failure) says what to do then: "Its machines can't be started on another worker, so you bring the worker back, and it starts its machines again." With As You Were they go on instead of starting again, when it was the server's Linux that crashed. After a hard reset or a power cut of a virtual server they start again from their disks with our build too, and for the machines it is no better there than virtax alone ([one run of each](results/ways-to-die/README.md)). What they had confirmed is another matter. With the kept folder `/keep`, 60 power cuts of a virtual server lost none of 58,182 confirmed blocks, and virtax alone lost some in both of its two ([how it was tried](results/disk-power/README.md)). <!-- fact: power-cuts-blocks-lost, power-cuts-blocks-confirmed, power-cuts-unchanged-that-lost -->

| After the crash | Three runs with As You Were | Three runs of virtax v0.1.19 alone |
| --- | ---: | ---: |
| Machines that went on where they were | 24 of 24 | 0 of 24 <!-- fact: cluster-ours-went-on, cluster-plain-old-went-on --> |
| Writes confirmed until the panic was seen that were on the disk afterwards | 1,431 of 1,431 | 0 of 1,487 <!-- fact: cluster-ours-confirmed-before-on-disk, cluster-plain-old-confirmed-before-on-disk --> |
| Those of them that were confirmed before the order to crash was given | 1,282 of 1,282 | 0 of 1,337 <!-- fact: cluster-ours-confirmed-before-order-on-disk, cluster-plain-old-confirmed-before-order-on-disk --> |

That virtax alone loses writes there, as in the last two rows, is its documented design. Its page on [disks](https://docs.virtax.dev/concepts/disks) says: "A worker that fails without warning loses what it hadn't pushed, at most 2 GiB per disk." <!-- not a result: a quote from virtax's page -->
From the first of these writes until the panic was seen on the console of the machine's server it was 2.7 s at the longest. <!-- fact: cluster-ours-wrote-s, cluster-plain-old-wrote-s -->
What virtax alone had written earlier was there: the marker that each machine wrote when it started was on 24 of 24 disks. <!-- fact: cluster-plain-old-marker-kept -->
The machines were 141.9 s old by then. In another kind of run they were 21.5 s old, and it was on 0 of 24: `docs/CLUSTER-TEST.md` says why (middle values). <!-- fact: cluster-plain-old-machine-age-s, cluster-plain-young-machine-age-s, cluster-plain-young-marker-kept -->

When only one of the servers crashed, its machines went on too: 12 of 12, in three runs. The machines of the other server answered all the time, 2,095 of 2,095 questions, and virtax gave no server up. <!-- fact: one-of-three-ours-went-on, one-of-three-ours-beside-answered, one-of-three-ours-called-dead -->

A machine counts as gone on only if it was not started again, still has two secrets that were only in its memory, and answers on both connections that were open before the crash. Two programs in two languages judge that from the raw files of each run.

What this does not show:

- The servers are virtual ones on one computer. No real server is in these runs.
- The crash is a panic of the servers' Linux. After a loss of power nothing is left in memory, and a machine starts again from its disk.
- A fourth server holds the shared storage and stays up.

`docs/CLUSTER-TEST.md` has every number, the other six runs of virtax alone, and the command. The files are in `results/cluster-ours`, `results/cluster-plain-old` and `results/one-of-three`.

## Without a computer of your own

1. Fork this repository on GitHub, and allow its workflows under **Actions**.
2. Choose **try** on the left, then **Run workflow**.
3. The page of the run ends with one line that says what came out: "./try ended with 0, both halves ran", or why there is no result. On a computer with a processor by Intel only the first half runs, and the page says so.

Ten such jobs took between 4.2 and 13.3 minutes. <!-- fact: try-public-shortest, try-public-longest -->
All ten ended with a round that counts: `results/ten-github-2.txt`. Those jobs ran the half with virtax alone. Our build ran there too, in a run of its own: six jobs, each on a new computer. Five played, and in 5 of 5 the machine carried on. The sixth had a processor that was left out before the run began ([`results/github-ours`](results/github-ours/README.md)). <!-- fact: ours-public-carried-on --> That build is not the one in the tables, and `docs/LIMITS.md` says on which computers its machine does not start. The ten ran in this repository. The workflow needs no secret and no right but to read, so it should run in a fork as well, which was not tried.

## What is new

virtax is its makers' work. New here since 23 December 2026 is everything outside `virtax/`, and every change to `virtax/` after the import commit named in `docs/VIRTAX-IMPORT.md`. How it works is in `docs/DESIGN.md`, and who can read and change what in `docs/SECURITY.md`.

## Limits

`./try` was run on Ubuntu 24.04 with processors by AMD and Intel, not on another Linux. The half with virtax alone also ran on ten fresh public computers of GitHub: `results/ten-github.txt`. Our build keeps machines only on processors by AMD so far: on a computer with one by Intel, `./try` runs the half with virtax alone and says so. Its servers are virtual computers: `docs/LIMITS.md` says what that leaves out, and gets a line with each part that comes in.
