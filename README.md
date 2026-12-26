# As You Were

When the host kernel of a virtax server panics, its machines fall silent for a few seconds and carry on where they were: same memory, same open connections, same confirmed writes.

We changed virtax v0.1.19 for that. A second Linux is loaded ahead of time, as for a crash dump, and waits in memory of its own. At the panic it takes over by `kexec`, and no firmware runs. It writes no dump: it gives each machine a new monitor over the memory that is still there.

For a server that fails, [virtax's own runbook](https://docs.virtax.dev/setup/worker-failure) says: "you bring the worker back, and it starts its machines again." After a panic this spares them that start, and with it the loss of all that was only in their memory.

| To see | Look here |
| --- | --- |
| what it does with virtax | [Built on virtax](#built-on-virtax), and call by call in [`docs/VIRTAX-CALLS.md`](docs/VIRTAX-CALLS.md) |
| what was hard about it | [How it works](#how-it-works), and [`docs/DESIGN.md`](docs/DESIGN.md) |
| whether it holds | [On a real server](#on-a-real-server) and [how it was tested](#how-it-was-tested) |
| what it costs | [On a day without a crash](#on-a-day-without-a-crash) |
| what it does not do | [Limits](#limits), and the whole list in [`docs/LIMITS.md`](docs/LIMITS.md) |
| it run | [Try it](#try-it) |

<!-- made by tests/pictures/draw.py -->

<picture>
<source media="(max-width: 640px)" srcset="docs/pictures/contrast-narrow.svg">
<img alt="The answers of one machine to a caller on another server. With virtax alone they stop at 672 when the server's Linux panics, and the connection is reset. With As You Were they stop at 636 for 1,931 ms, go on with 637 and rise to 1,494." src="docs/pictures/contrast.svg"> <!-- fact: rented-2-silence-b-1 -->
</picture>

<!-- end of what draw.py made -->

Both are crashes of the [real server](#on-a-real-server) below, with the same seed: [with virtax alone](results/rented-controls-2/README.md) and [with As You Were](results/rented-2/README.md). With virtax alone the server restarted, the machine started again from its disk, and a new connection was answered after 67.9 s. The old one was lost. <!-- not a result: new_connection_ms of one control -->

A Postgres transaction, open while the server under it panics:

<!-- made by tests/pictures/draw.py -->

<picture>
<source media="(max-width: 640px)" srcset="docs/pictures/commit-narrow.svg">
<img alt="Two sessions of psql in which the same is typed while the Linux of the machine's server panics. With virtax v0.1.19 alone COMMIT gets no answer: the connection is lost 7.49 s after the panic, and psql says that it is not connected to a database. With As You Were COMMIT is answered 1.14 s after the panic, and the row is there, with the same transaction, 732, and the same process, 55." src="docs/pictures/commit.svg"> <!-- not a result: two sessions, read from their recordings -->
</picture>

<!-- end of what draw.py made -->

The two sessions as they were recorded, on two virtual servers: [with virtax alone](results/psql-pair/plain/psql.cast), [with As You Were](results/psql-pair/ours/psql.cast).

On the real server it was the same, in the one crash that we made for it. A program typed COMMIT one second after the order to crash. The answer came 1.781 s after it was sent, from the same process and in the same transaction ([its recording](results/rented-commit-1/README.md)). <!-- fact: rented-commit-1-waited-s, rented-commit-1-sent-after-order-s, rented-commit-1-went-on -->

## On a real server

We rented a server and made its Linux panic, while a caller on another server talked to a machine on it.

| | virtax v0.1.19 alone | with As You Were |
| --- | --- | --- |
| Crashes after which the machine went on | 0 of 3 | 3 of 3 <!-- fact: rented-controls-2-went-on-metal-plain-59704e32, rented-2-went-on-metal-59704e32-59704e32 --> |
| The caller's open connection | lost. The server restarted, the machine started again, and a new connection was answered after 65 s to 68 s | kept, and silent for 1,931 ms, 2,029 ms and 2,019 ms <!-- not a result: rented-2-silence-b-1 to b-3, and new_connection_ms of three controls --> |
| Confirmed writes that were on the disk afterwards | 0 of 1,044, in rounds that crashed 4 to 7 s after the first write: by virtax's design a write is confirmed before the drive has it | 920 of 920 <!-- fact: rented-controls-2-confirmed-before-on-disk-metal-plain-59704e32, rented-2-confirmed-before-on-disk-metal-59704e32-59704e32, rented-controls-2-short-s --> |

The [plan of the six](results/rented-2/before.md) was public before the first, and all six are shown: [with As You Were](results/rented-2/README.md) and [with virtax alone](results/rented-controls-2/README.md), with the same three seeds on both sides. Of the two seconds of silence, 785 to 813 ms passed until the second Linux ran our program, and another 1,037 to 1,062 ms until the drives, the network and the machine were back ([step by step](docs/NUMBERS.md#what-is-in-the-two-seconds-of-silence)). <!-- fact: rented-2-within-linux, rented-2-within-back --> In two more controls we left a part of ours out, once the kept disk and once the record of the processors. `raise status` said before the crash that the machine was not protected, and it did not go on. <!-- not a result: d-no-disk and d-no-capture of results/rented-controls-2 -->

Then we crashed it four times [with eight machines at once](results/rented-traps-1/README.md), whose processors set hardware breakpoints and counted them all the while: 32 of 32 went on. Of the 24 without a fault that we had planted, none missed a breakpoint. <!-- fact: rented-traps-1-went-on, rented-traps-1-whole --> An [earlier build](results/rented-1/README.md) went on after 3 of 3 crashes of the same server, with one machine. <!-- fact: rented-1-went-on-metal-35828c8b-35828c8b -->

## On a day without a crash

It costs something on every day. We measured that on the same server, one build after the other, by a [plan that was public before](results/rented-cost-1/before.md).

- **A synced write takes 1.8 times as long as with virtax alone.** <!-- fact: rented-cost-1-write-ratio -->
  - One of 4096 bytes took 258 and 228 microseconds in our two measurements (the median of each), and 130 microseconds with virtax alone. <!-- fact: rented-cost-1-write-before-us, rented-cost-1-write-after-us, rented-cost-1-write-makers-us, rented-cost-1-write-bytes -->
  - 67 of 36,000 took longer than a millisecond, the longest 43 milliseconds. With virtax alone none of 18,000 did. <!-- fact: rented-cost-1-write-over-1-ms, rented-cost-1-write-longest-ms, rented-cost-1-write-makers-over-1-ms -->
  - Our reading of the reason, which we did not measure apart: with ours the write is on the server's own drives before it is answered. [virtax's page](https://docs.virtax.dev/internals/storage#writes-and-flushes) says of its flush: "It waits neither for the worker's own disk nor for the pool."
- **What one gets for it:** after our three crashes of that server 920 of 920 confirmed writes were on the disk. After the three with virtax alone it was 0 of 1,044. Those came 4 to 7 seconds after the first write, and a longer round loses only the newest ([the numbers](docs/LIMITS.md)). <!-- fact: rented-2-went-on-metal-59704e32-59704e32, rented-2-confirmed-before-on-disk-metal-59704e32-59704e32, rented-controls-2-confirmed-before-on-disk-metal-plain-59704e32, rented-controls-2-short-s -->
- **Each time a processor leaves a machine and comes back takes 1.06 times as long,** 1.54 microseconds and not 1.45. That was measured with one kind of exit, the CPUID instruction. <!-- fact: rented-cost-1-exit-ratio, rented-cost-1-exit-before-us, rented-cost-1-exit-makers-us -->
- Answers to a caller, starts of a program and counting took at most about 1 of 100 longer. For an answer our measurement does not rule out up to 7 of 100. <!-- not a result: rounded from results/rented-cost-1/number.txt -->
- 13,120 MiB of the server's 32 GiB are set aside for good: 10 GiB that are kept, and 2,880 MiB for the second Linux. <!-- not a result: the server's own settings, server.txt of the page -->

[All times, the control and the rule for the word "slower"](results/rented-cost-1/README.md).

## How it works

![A second Linux takes over, the machines' memory stays, and their callers keep their connection.](docs/pictures/how.svg)

1. **Before.** The machines' memory lies in a region that this server's Linux does not use for itself. The second Linux is loaded and waits.
2. **The panic.** Each processor of the server writes down the state of the machine's processor that it was running. One jumps into the second Linux. No firmware runs, so what is in memory stays there.
3. **Silence.** A card can go on writing into memory after its Linux is dead. So the second one takes each card's right to reach memory away (PCI bus mastering), or its own kernel has reset the card.
4. **Back.** It puts network and storage back, and gives every machine a new monitor over its old memory. The machine goes on where it stood, and its callers' TCP sends again what got no answer.
5. **The rest.** The server's own system starts beside the running machines, and virtax's worker takes them back without a start.

When a check of the server fails on the way, no machine goes on, and the server restarts as it would have. When a check of one machine fails, that one is refused with the reason and the others go on. It then waits until a person stops it, and can start from its disk after that ([more](docs/RAISED.md)). When there is no other machine, the server restarts as well, and virtax starts the machine from its disk. [`docs/DESIGN.md`](docs/DESIGN.md) names the code of each step.

## For virtax's engineers

- **What we changed.** 267 files of virtax, 103 of them new: 29,078 lines of code and 32,676 of tests. The largest part is the monitor, which writes down each device as it changes. <!-- not a result: counted with git diff --numstat -->
- **What could leave your tree again.** [`docs/HOOKS.md`](docs/HOOKS.md) names six small hooks, says which files each one takes out, and what cannot become a hook. Two are built, as [patches](docs/hooks) on v0.1.19, and [tried](results/two-hooks/README.md) on a server with it.
- **What it costs in memory.** The machines' memory is set aside at boot. The second Linux needs 1,824 MiB more on a server with 4 processors and four machines. <!-- not a result: what raise/install/size.sh sums up -->
- **What it costs at each write and at each exit** of a processor stands [above](#on-a-day-without-a-crash), measured on the real server. Our module hooks KVM's `kvm_entry` and `kvm_exit`.
- **What has to be off.** Interrupt controllers in the processor (AVIC, which virtax's installer switches on), encrypted machines (SEV), Secure Boot, and tools that save a crash dump.
- **A processor that hangs.** Linux's own watchdog makes a panic of it after about half a minute. In two runs on virtual servers 8 of 8 machines then went on, with 31.6 s of silence at the longest. <!-- fact: ways-to-die-ours-hang-went-on, ways-to-die-ours-hang-silent-s -->
- **Why not Linux's own Live Update.** [Live Update](https://docs.kernel.org/core-api/liveupdate.html) takes a running server from one kernel to the next, and the old kernel hands over what is to be kept. It needs the old kernel to work and to hand things over in order. After a panic it does neither.
- **Why not a standby or a live move.** A standby holds a second copy of all memory on another server. A move needs a Linux that still runs. Here the memory is already where it has to be, and only the Linux is gone.
- **Why not virtax's own points.** A point is a machine at one instant, and virtax holds the machine still to take it. A machine that starts again from its last point has lost all that it answered since. Here the memory stays where it is, and the monitor writes down each change of a device as it happens ([more](docs/DESIGN.md#why-not-virtaxs-saved-points)).

## How it was tested

The counted rounds were ordered before they were played, and programs judge them from the raw files. Those of the first row have two judges, written apart from each other in Python and in Go, and [a third count](tests/second-count/README.md) that was written from the raw files alone, without a look at the judges. All three agree on them.

| What happened to the server | With As You Were | The same without it, or without a part |
| --- | --- | --- |
| Panic of a rented server | the machine went on after 3 of 3 crashes <!-- fact: rented-2-went-on-metal-59704e32-59704e32 --> | virtax alone: 0 of 3. Without a part of ours: 0 of 2 <!-- fact: rented-controls-2-went-on-metal-plain-59704e32, rented-controls-2-went-on-metal-59704e32-59704e32 --> |
| Panic of that server with eight machines on it | 32 of 32 machines went on. With nothing left out on purpose, 24 of 24 missed no trap of a hardware breakpoint either ([how](results/rented-traps-1/README.md)) <!-- fact: rented-traps-1-went-on, rented-traps-1-whole --> | in the last of the crashes four writes were left out on purpose in one machine: all four were found, and nothing else |
| Panic with sessions of psql, redis-cli and curl open | all three went on after 3 of 3 crashes, with the older build 35828c8be2ca <!-- fact: stock-went-on-ours --> | 0 of 3 <!-- fact: stock-went-on-plain --> |
| A whole cluster of three panics within one second | 24 of 24 machines went on, in three runs with the release 59704e324c85. With the build 00354d0e3820 before it: 24 of 24, in three more <!-- fact: three-59704e324-all-went-on, cluster-ours-went-on --> | 0 of 24 <!-- fact: cluster-plain-old-went-on --> |
| One of the three panics | 12 of 12 machines went on, in three runs with the release, and 12 of 12 in three with the build before it. Meanwhile the 12 machines of the other server answered 2,098 of 2,098 questions in the runs with the release, the slowest in 128 ms <!-- fact: three-59704e324-one-went-on, one-of-three-ours-went-on, three-59704e324-one-beside-answered, three-59704e324-one-beside-slowest-ms --> | virtax alone: 0 of 4, in one run <!-- fact: one-of-three-plain-went-on --> |
| Panic of a server on GitHub's public computers, by `./try` | the machine and its caller's open connection went on after 21 of 22 judged crashes, with the older build 9f075e0ac7ff <!-- fact: ours-public-carried-on -->; 11 more rounds ended without a verdict <!-- fact: ours-public-not-judged --> | virtax v0.1.21 alone: machine, memory and connection [lost](results/github-plain-0.1.21/README.md) in 4 of 4 judged crashes <!-- fact: plain-0.1.21-lost -->; 1 more round ended without a verdict <!-- fact: plain-0.1.21-not-judged --> |
| Power cut, on drives that forget all or part of what was not flushed | none of 328,119 confirmed blocks lost in 60 cuts. The machine itself starts again from its disk <!-- fact: forgets-2-blocks-lost, forgets-2-blocks-confirmed --> | the flush left out: the storage server refused the disk in 10 of 10 cuts <!-- fact: forgets-2-no-flush-that-lack --> |

All but the first two rows are virtual servers. In the two rows of the cluster a fourth server with the shared storage stays up.

**The cluster waited longer with the release than in the runs before it:** 2.7 to 5.6 s with 3.3 in the middle, not 1.4 to 2.3 with 1.6. It seems to be the computer and not the build: the older build waited as long on it, in [two uncounted runs of each](docs/CLUSTER-TEST.md). <!-- fact: three-59704e324-all-silent-s, cluster-ours-silent-s -->

**The round that was lost:** on one of GitHub's computers the machine went on, but its caller's old connection gave its last answer 19.7 s after the crash. We do not know why. <!-- fact: ours-public-lost, ours-public-lost-silent-after --> In the rounds there an old connection was asked until 20.8 s after the crash at the longest, so a loss that comes later would not have shown. <!-- fact: ours-public-last-answer-longest --> On the real server an old connection of a machine beside the counted one was asked for ten minutes after each of the three crashes, and it [answered to the end](results/rented-2/README.md) in all three. <!-- not a result: old.txt of the three rounds in results/rented-2 -->

What was played on the release itself before it was used is in [`results/release-gates`](results/release-gates/README.md). [`docs/NUMBERS.md`](docs/NUMBERS.md) names the build of each number and the rounds without a verdict, and [`tests/facts.py`](tests/facts.py) holds the numbers of these pages against the result files. [`CLAIMS.md`](CLAIMS.md) has our main claims, each with its code, its test and its result file, and [`results/README.md`](results/README.md) says what each folder of raw files is.

<!-- made by tests/pictures/draw.py -->

<picture>
<source media="(max-width: 640px)" srcset="docs/pictures/silences-narrow.svg">
<img alt="How long nothing came over each open connection when its server's Linux panicked. With virtax alone 35 lines, 31 of 6,667 to 14,816 ms and 4 of 65,461 to 68,867 ms, each lost. With As You Were 83 lines of 1,253 to 5,554 ms, and each went on." src="docs/pictures/silences.svg"> <!-- not a result: counted from the raw files -->
</picture>

<!-- end of what draw.py made -->

<details>
<summary>One server, with virtax alone and with our build</summary>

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

</details>

## Built on virtax

virtax runs the machines, their disks, their network and the cluster. This is what we use of it and what we changed in it:

- **Kernel module**, changed: a machine's pages come from memory that is kept, and in a panic each processor writes down its machine's state ([`c/page.c`](virtax/worker/kernel/c/page.c), [`c/crash.c`](virtax/worker/kernel/c/crash.c)).
- **Machine monitor**, changed: it writes down the state of its devices as they change, and a new monitor goes on from there ([`keep/record.rs`](virtax/worker/vmm/src/keep/record.rs), [`vm/mod.rs`](virtax/worker/vmm/src/vm/mod.rs)).
- **Storage server**, changed: with the folder `/keep`, which our installer makes, [a write is on the server's own drive before it is confirmed](docs/ONE-WRITE.md), and virtax's list of open disk requests outlives the crash ([`engine/store.rs`](virtax/worker/storage/src/engine/store.rs), [`vhost/inflight.rs`](virtax/worker/storage/src/vhost/inflight.rs)).
- **Network**, used and changed: `Network::tap` gives a machine its network card, and `Network::carry_for` takes its connections along in a move. After a crash `tap` and `carry`, its shorter form, put both back ([`network.rs`](virtax/worker/network/src/network.rs), called in [`raise/net/src/taps.rs`](raise/net/src/taps.rs)).
- **Worker**, changed: it finds the machines that run already and takes them back without a start ([`work/raised.rs`](virtax/worker/bin/src/work/raised.rs)).
- **`vx`**, used to make, move and reach machines. `vx machine back --silent` asks the cluster first now, and refuses while that still calls the machine's server alive. Without an answer it goes on as before ([`machine.rs`](virtax/cli/src/machine.rs)).
- **The makers' guest**, its kernel and its first program, is used as published.

`raise` is the program of ours that loads the second Linux and says whether a server is protected. The cases in which it says yes and should say no stand near the top of [`docs/LIMITS.md`](docs/LIMITS.md). [`docs/VIRTAX-CALLS.md`](docs/VIRTAX-CALLS.md) goes through the calls and changes one by one, and says what breaks without each.

## Faults we found in virtax

What we build stands on virtax's storage, so we tested that part closely. We reported these six: the four on storage each with a test that shows it, the fifth with its packets, the sixth with a loop that makes it happen. virtax's makers confirmed all six within hours. Thank you for that, and for the repairs.

| Report | What happens | State |
| --- | --- | --- |
| [2024](https://github.com/boxd-sh/virtax/issues/2024) | When small writes to one disk wait together for room in the pool, an older one can land on top of a newer one that was already answered. | Repaired in v0.1.21 |
| [2057](https://github.com/boxd-sh/virtax/issues/2057) | When the cluster misses that a disk was frozen, a write that is flushed after it reads as zeros once the storage server has started again. | Repaired in v0.1.21 |
| [2069](https://github.com/boxd-sh/virtax/issues/2069) | When the pool fails both reads of a disk's checkpoints, the disk opens all the same, and most of its blocks read as zeros. | Repaired on virtax's main branch in [#2073](https://github.com/boxd-sh/virtax/pull/2073), after v0.1.21 |
| [2164](https://github.com/boxd-sh/virtax/issues/2164) | When virtax's worker starts again and the monitor of a running machine is slow to answer, the worker lets that machine's disk go. | Repaired on virtax's main branch in [#2173](https://github.com/boxd-sh/virtax/pull/2173), after v0.1.21. [The same test](results/silent-monitor-2/README.md) let the disk go in 5 of 5 turns before it, and in none of 5 with it <!-- fact: silent-monitor-before-let-go, silent-monitor-repair-let-go --> |
| [2172](https://github.com/boxd-sh/virtax/issues/2172) | When a machine was moved away and its old server restarts, that server can reset a connection that the machine had opened to the outside ([the packets](results/outbound-reset/README.md)). | Confirmed. A first repair follows in the release after v0.1.21 |
| [2199](https://github.com/boxd-sh/virtax/issues/2199) | When a server starts, udev can write another hardware address over the one of the worker's network device. Then the machines of that server get no answer from outside. | Confirmed. The repair follows in the release after v0.1.21. This tree has [one of its own](results/net/README.md#the-hardware-address-of-the-workers-device) |

We made them happen in tests and have not seen them on a server in use. This tree has a repair of its own for 2024, and on a server that keeps machines it holds back 2164. A seventh report of ours, [2062](https://github.com/boxd-sh/virtax/issues/2062), said too much, and we corrected it there: [what is left of it](results/disk-replugged/README.md).

## Limits

- **After a comeback nothing waits behind the machines.** The server runs on the second Linux until somebody restarts it, and `raise status` says NOT PROTECTED until then. A second crash takes the machines, and so does the restart. The way out is another server: in 3 of 3 rounds on virtual servers the machine was moved there first, and home after the restart, on one open connection ([how](docs/INSTALL.md#after-a-crash)). <!-- fact: away-ours-59704e324-went-on -->
- **One real server, and each panic was ordered.** It was an AMD EPYC 4245P that had just been started, with one, three or eight small machines on it, each with one disk. Everything else ran on virtual servers.
- **Processors by AMD and one build of the kernel:** `7.0.0-56-generic` of Ubuntu 24.04. On another one the server is not protected, and `raise status` says so.
- **After a hard reset or a power cut** the machines start again from their disks, as with virtax alone.
- **A machine can run twice when an operator gives it away.** After `vx machine back --silent` right after a crash, its own server can bring it back as well, until it hears from the cluster again. Our `vx` refuses that while the cluster still calls the server alive ([when it does not, and what is lost](docs/LIMITS.md)).
- **It stands on virtax v0.1.19.** v0.1.20 and v0.1.21 came out on 24 and 25 December, after this tree was made. [`docs/LIMITS.md`](docs/LIMITS.md) names the faults that they repaired and this tree still has. <!-- not a result: dates of releases -->
- **For cards of two drivers**, `virtio-pci` and `uhci_hcd` (old USB controllers), it is taken on trust that the reset of the second Linux stopped them.
- **Connections through virtax's own channel** (`vx run`, `vx ssh`) and through `vx host` always end.

[`docs/LIMITS.md`](docs/LIMITS.md) has the whole list.

## Try it

On an x86-64 Linux computer with KVM:

```
git clone https://github.com/StephenSook/as-you-were.git && cd as-you-were && ./try
```

It makes a virtual server with virtax v0.1.19 as published, talks to a machine there from outside, makes the server's Linux panic, and shows what became of the machine. Then it does the same with our build, once that is published, and prints both side by side.

It names what the computer lacks and asks before it repairs it. It asks for 9.4 GB of free memory and 11 GB of disk. `./try plain`, with virtax alone, asks for 5 GB and 8 GB. <!-- not a result: estimates, rounded up -->
`./try check` counts the recorded rounds again on any computer with Python, and ends with the eight crashes of the real server. `./try forget` takes the servers away and says what it leaves. <!-- not a result: the rounds of results/rented-2 and results/rented-controls-2 -->
On a processor by Intel only the half with virtax alone runs, and `./try` says so.

**Without a computer of your own:** fork this repository, allow its workflows under **Actions**, choose **try** and then **Run workflow**. The page of the run ends with a line that says what came out, or why nothing did. That it runs in a fork was not tried.

[`docs/INSTALL.md`](docs/INSTALL.md) is for a server of your own. [Other pictures](docs/pictures/README.md) show the server's own console.

## What is new

virtax is its makers' work. New here since 23 December 2026 is everything outside `virtax/`, and what changed in it after the commit in [`docs/VIRTAX-IMPORT.md`](docs/VIRTAX-IMPORT.md).

Which licence holds for which part stands in [`LICENSE`](LICENSE).
