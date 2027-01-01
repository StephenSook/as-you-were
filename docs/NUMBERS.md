# The numbers of the front page and of the pages behind it

## Which build each one is from

The build of a release is made once. Rounds were played while I built, so the numbers of `README.md`, [EARLIER-BUILDS.md](EARLIER-BUILDS.md) and [MORE-TESTS.md](MORE-TESTS.md) are from several builds of mine. A build is named by its commit ([some have another id in this repository](COMMITS.md)), and each folder has the raw files.

| What these pages show | My build | virtax beside it | Files |
| --- | --- | --- | --- |
| The picture of the two sessions of `psql` | 59704e324c85 | v0.1.19 | `results/psql-pair` |
| The session of `psql`, and those of `redis-cli` and `curl` | 35828c8be2ca | v0.1.19 | `results/stock` |
| The small Kubernetes | de53afe1b208 | v0.1.19 | `results/k3s` |
| The build that I hand in: ten rounds of two crashes of a real server, and 25 crashes that died in other ways | 969a6ec05115, a lab commit, public as `fb0fea232ff3`, the same tree | - | `results/rented-11`, `results/rented-12` | <!-- not a result: a row that names two folders -->
| The same build on a third real server: 50 rounds of two crashes, `pgbench`, and the same crash with and without the keeping | 969a6ec05115 | v0.1.19, beside `pgbench` | `results/rented-13` | <!-- not a result: a row that names a folder -->
| The same on that server with a new system, set up from the public pages alone: five rounds of two crashes, and who may read what | 969a6ec05115 | - | `results/rented-15` | <!-- not a result: a row that names a folder -->
| The build before it: eight crashes of a real server in a row, the row that was lost, and 25 crashes that died in other ways | 16489dd1d84f, a lab commit | v0.1.19, beside the lost row | `results/rented-8`, `results/rented-9`, `results/rented-10` | <!-- not a result: a row that names three folders -->
| The 100 crashes of the real server | de53afe1b208 | - | `results/rented-4` | <!-- not a result: a row that names a folder -->
| The real server with the same build, and with eight machines on it | de53afe1b208 | - | `results/rented-3`, `results/rented-traps-2` |
| The real server beside virtax alone, and the picture at the top | 59704e324c85 | v0.1.19 | `results/rented-2`, `results/rented-controls-2` |
| That server with eight machines on it, before that | 59704e324c85 | - | `results/rented-traps-1` |
| One COMMIT on that server | 59704e324c85 | - | `results/rented-commit-1` |
| The same server with an earlier build | 35828c8be2ca | v0.1.19 | `results/rented-1`, `results/rented-controls-1` |
| What it costs on a day without a crash | 59704e324c85 | v0.1.19 | `results/rented-cost-1` |
| The same with the build that I hand in, on the third server | 969a6ec05115 | v0.1.19 | `results/rented-14` | <!-- not a result: a row that names a folder -->
| The three ways to go on, but for its first row | de53afe1b208 | v0.1.21 | `results/points` |
| The answer to COMMIT that crashes a virtual server | de53afe1b208 | v0.1.19 | `results/commit` |
| The hundred crashes in a row on two virtual servers | 56b716047fa7 | - | `results/hundred` |
| A machine with three disks | de53afe1b208 | v0.1.19 | `results/three-disks` |
| A machine that is moved away after a comeback, and home again | 59704e324c85 | v0.1.19 | `results/away` |
| The table of virtual servers | 00354d0e3820 | v0.1.19 | `results/vx`, `results/plain-0.1.19-1` and those beside it |
| The cluster, and one server of three | 59704e324c85 | v0.1.19 | `results/three-59704e324`, `results/cluster-plain-old` |
| The same, in the runs before it | 00354d0e3820 | v0.1.19 | `results/cluster-ours`, `results/one-of-three` |
| The power cuts | 231908b2ee70, with programs built from 3862bc7ddb6c. In both, `virtax/` and `raise/` are those of 59704e324c85 | - | `results/disk-forgets-2` |
| The crashes with my build on computers of GitHub | 9f075e0ac7ff | v0.1.19 in most of them | `results/github-ours` |
| The longer look with the build that I hand in, on 200 computers of GitHub | 969a6ec05115 | - | `results/github-long` | <!-- not a result: a row that names a folder -->
| A crash while a program starts, and a second crash during the comeback, on computers of GitHub | 969a6ec05115 | - | `results/moments` |
| `./try` with both halves on a computer of GitHub, one round each | 969a6ec05115 | v0.1.19 | `results/github-both-halves` |
| Ten jobs on computers of GitHub, and the boxd machine | - | v0.1.18 | `results/ten-github-2.txt`, `results/try-boxd-3` |

## The writes on the real server

[The comparison on the real server](EARLIER-BUILDS.md#on-a-real-server)

The last row is about writes of a few seconds. In virtax, [by design](https://docs.virtax.dev/internals/storage#writes-and-flushes), a flush can return before the write reaches the drive, and [older writes survived](../results/rented-controls-2/README.md) in one longer test.

The 1,044 writes with virtax alone and the 920 with my build say nothing about speed. The three seeds are the same on both sides, so in each pair the same side spoke first. In the pair where the caller did, there are about four times as many writes as in the pair that crashed as early and where the machine did. The two numbers count what was confirmed when the panic showed on the server's console. The column `confirmed` in each `again.txt` counts the later writes of a round too. How long a write takes was measured apart, in `results/rented-cost-1`. <!-- not a result: `first` in judged/rounds.jsonl -->

## On a day without a crash

I published the [plan](../results/rented-cost-1/before.md) first. On the rented server, I measured my build, virtax alone, then mine again. The build was `59704e324c85`, an older one. Each comparison here is with virtax v0.1.19 alone. The writes came one at a time: each began when the one before had ended, so one long wait counts once.

- **Synced writes** of 4096 bytes took **1.8 times as long** as with virtax alone. Median times were 258 and 228 microseconds against 130 microseconds. The 1.8 is not made from these three rounded middles. It is 1.809, made from each machine's own times ([`number.py`](../results/rented-cost-1/number.py)). <!-- fact: rented-cost-1-write-bytes, rented-cost-1-write-ratio, rented-cost-1-write-before-us, rented-cost-1-write-after-us, rented-cost-1-write-makers-us -->
- **Slow writes.** With my build, 67 of 36,000 took over a millisecond. With virtax alone, none of 18,000 did. My longest took 43 milliseconds. <!-- fact: rented-cost-1-write-over-1-ms, rented-cost-1-write-longest-ms, rented-cost-1-write-makers-over-1-ms --> In [a later measurement](../results/rented-cost-2/README.md) 3 of 36,000 did with virtax alone. <!-- fact: rented-cost-2-write-stock-over-1-ms --> The longest of them took 3.3 milliseconds. <!-- not a result: rounded from the table there -->
- **A CPUID exit and return** took **1.06 times as long**. I timed only that kind of exit. <!-- fact: rented-cost-1-exit-ratio -->
- **Replies** took about 1 percent longer than with virtax alone in my test. I can't rule out a slowdown of about 7 percent. <!-- not a result: rounded from results/rented-cost-1/number.txt -->
- **Memory.** I reserved 13,120 MiB of 32 GiB at boot, including 10 GiB of kept memory and 2,880 MiB for the second Linux. <!-- not a result: server settings in server.txt -->

**With the build that I hand in** a synced write took 1.521 times as long as with virtax alone on the [third server](../results/rented-14/README.md): 235 microseconds against 154, the middle ones. <!-- fact: rented-14-write-ratio, rented-14-write-before-us, rented-14-write-after-us, rented-14-write-makers-us --> A CPUID exit and return took 1.06 times as long. <!-- fact: rented-14-exit-ratio --> Of 36,000 synced writes with mine 29 took over a millisecond, the longest 3 milliseconds, and with virtax alone 3 of 18,000. <!-- fact: rented-14-write-over-1-ms, rented-14-write-longest-ms, rented-14-write-makers-over-1-ms --> That 1.521 is less than 1.8 does not show that this build is faster: it is another server, and there virtax alone was slower too. The front page has the larger number first, as [the plan](../results/rented-14/before.md) says. It is a second plan for that server, because one of the three measurements of [the first one](../results/rented-13/README.md#part-2-no-price) broke off before it had begun.

Waiting for the drive may explain the slower writes. I [didn't measure that wait separately](../results/rented-cost-1/README.md). With [a later build](../results/rented-cost-2/README.md) a synced write took 1.716 times as long for a machine that is not kept, and 1.748 times for one that is. <!-- fact: rented-cost-2-write-sync-stock, rented-cost-2-write-keep-stock -->

**Where my build loses.** Each thing that the rule of [the plan](../results/rented-cost-1/before.md) calls slower than with virtax v0.1.19 alone, in all three measurements. The slow writes are here too, although that rule does not look at them. It calls nothing faster.

| What was timed | virtax alone | My build | Mine takes | Build, and where |
| --- | ---: | ---: | ---: | --- |
| A synced write, the middle one | 130 microseconds | 258 microseconds, and 228 microseconds in the second start | 1.8 times as long | 59704e324c85, `results/rented-cost-1` <!-- fact: rented-cost-1-write-makers-us, rented-cost-1-write-before-us, rented-cost-1-write-after-us, rented-cost-1-write-ratio --> |
| The same, for a machine that is kept | 128 microseconds | 227 microseconds | 1.748 times as long | 592c7376d606, a lab commit, `results/rented-cost-2` <!-- fact: rented-cost-2-write-stock-us, rented-cost-2-write-keep-us, rented-cost-2-write-keep-stock --> |
| The same, for one that is not kept | 128 microseconds | 222 microseconds | 1.716 times as long | the same <!-- fact: rented-cost-2-write-stock-us, rented-cost-2-write-sync-us, rented-cost-2-write-sync-stock --> |
| The same, with the build that I hand in | 154 microseconds | 235 microseconds in both starts | 1.521 times as long | 969a6ec05115, `results/rented-14` <!-- fact: rented-14-write-makers-us, rented-14-write-before-us, rented-14-write-after-us, rented-14-write-ratio --> |
| Synced writes that took over a millisecond | 0 of 18,000 | 67 of 36,000 | - | 59704e324c85 <!-- fact: rented-cost-1-write-makers-over-1-ms, rented-cost-1-write-over-1-ms --> |
| The same, for a machine that is kept | 3 of 36,000 | 23 of 18,000 | - | 592c7376d606 <!-- fact: rented-cost-2-write-stock-over-1-ms, rented-cost-2-write-keep-over-1-ms --> |
| The same, for one that is not kept | 3 of 36,000 | 30 of 18,000 | - | the same <!-- fact: rented-cost-2-write-stock-over-1-ms, rented-cost-2-write-sync-over-1-ms --> |
| The same, with the build that I hand in | 3 of 18,000 | 29 of 36,000 | - | 969a6ec05115 <!-- fact: rented-14-write-makers-over-1-ms, rented-14-write-over-1-ms --> |
| One CPUID exit and return, the middle one | 1.45 microseconds | 1.54 microseconds, and 1.53 microseconds in the second start | 1.06 times as long | 59704e324c85 <!-- fact: rented-cost-1-exit-makers-us, rented-cost-1-exit-before-us, rented-cost-1-exit-after-us, rented-cost-1-exit-ratio --> |
| The same, for a machine that is kept | 1.46 microseconds | 1.55 microseconds | 1.058 times as long | 592c7376d606 <!-- fact: rented-cost-2-exit-stock-us, rented-cost-2-exit-keep-us, rented-cost-2-exit-keep-stock --> |
| The same, with the build that I hand in | 1.42 microseconds | 1.5 microseconds, and 1.51 microseconds in the second start | 1.06 times as long | 969a6ec05115 <!-- fact: rented-14-exit-makers-us, rented-14-exit-before-us, rented-14-exit-after-us, rented-14-exit-ratio --> |

Four more are not in the table, because they were measured in other ways:

- **A database in a machine,** with the build that I hand in, on a [third server](../results/rented-13/README.md#pgbench-beside-it). `pgbench` with 8 clients did 6,684 transactions a second with virtax alone and 3,887 with mine, the middle runs. That is 1.72 times, and each of its three runs was faster than all six of mine. <!-- fact: rented-13-pgbench-8-makers, rented-13-pgbench-8-mine, rented-13-pgbench-8-ratio, rented-13-pgbench-8-apart --> With one client it was 1.079 times, and by the plan's rule that is not seen, because the runs overlap. <!-- fact: rented-13-pgbench-1-ratio --> I had expected 1.2 to 2 times there, and that did not come. <!-- not a result: what the plan had expected --> [Measured again](../results/rented-14/README.md#pgbench) on that server it was 1.702 times with 8 clients, and with one client 1.104 times, not seen either. <!-- fact: rented-14-pgbench-8-ratio, rented-14-pgbench-1-ratio --> The two do not promise the same: with mine a synced write is on the server's own drive before it is answered, and virtax's page on [writes and flushes](https://docs.virtax.dev/internals/storage#writes-and-flushes) says of a flush there: "It waits neither for the worker's own disk nor for the pool." <!-- not a result: the plan's words, and virtax's -->
- **The storage server by itself,** asked by a program of the test on a busy server. A write took 23.3 microseconds with the kept folder, and 8.0 microseconds without it, as virtax runs it ([its file](../results/disk-write-time/latency.txt)). <!-- fact: disk-write-kept-median, disk-write-plain-median -->
- **A new page of memory.** One from the kept region took 1.108 times as long at the first touch as one of the kernel's, and 1.311 times at a copy on write, on a busy server ([what else is known of it](LIMITS.md#the-module-that-keeps-the-memory)). <!-- fact: first-touch-kept-before-the-crash-ratio, copy-up-kept-before-the-crash-ratio -->
- **On virtual computers of others** a machine of mine needs much longer until its first answer ([the table](LIMITS.md#what-try-does-and-does-not-show)).

**Where the two are even.** For a synced write I measured no size and no load at which they are. Each of these writes had 4096 bytes and began when the one before had ended, and only one machine worked at a time. I did not measure larger writes, or many at once. <!-- fact: rented-cost-1-write-bytes -->

For four other things the rule saw no difference in any of the three measurements: a question and its answer, the start of a small program, the same start later in the turn, and counting on one processor. That does not mean that they cost nothing. How large a difference could still be is in the tables of [the first](../results/rented-cost-1/README.md), [the second](../results/rented-cost-2/README.md) and [the third](../results/rented-14/README.md#the-times). A CPUID exit of a machine that is not kept took 1.014 times as long, and the rule does not call that slower. <!-- fact: rented-cost-2-exit-sync-stock -->

### AVIC in the price

With AVIC the processor runs a machine's interrupt controller itself. virtax's installer switches it on, and mine switches it off. So the numbers above have that in them too. What each measurement had:

| Measurement | With virtax alone | With my build | Where it stands |
| --- | --- | --- | --- |
| [The first](../results/rented-cost-1/README.md) | on | off | `server.txt` of each start. The [change to virtax alone](../results/rented-controls-2/turn-1-plain.txt) has it by its name: `N` with mine, and `Y` after mine was taken off |
| [The second](../results/rented-cost-2/README.md) | on, in both starts | off, in both starts | `server.txt` of each start |
| [The third](../results/rented-14/README.md) | not recorded | off | My build keeps no machine while AVIC is on, and it kept all six in both starts (`made.txt`) |

Those `server.txt` have three values without their names. They are `avic`, `npt` and `nested` of `kvm_amd`, in this order: `Y`, `Y` and `1` with virtax alone, and `N`, `Y` and `1` with mine. The files do not say so: the command that wrote them read those three in that order, and it is not in this repository. The change in the first row's linked file, which names `avic`, agrees. In the third I expect that it was on with virtax alone, because taking my build off takes my setting back, as [seen on the first server](../results/metal/avic/switch.txt). How much of the difference comes from AVIC I have not measured. <!-- not a result: settings, read in the files that the table names -->

## What is in the two seconds of silence

In the three counted crashes of the rented server with 59704e324c85 (`results/rented-2`) the caller heard nothing for 1,931, 2,029 and 2,019 ms. `tests/rounds/two_seconds.py` takes them apart from the files of the rounds. Each line begins where the one above it ends. <!-- not a result: what the table shows -->

| What happens | b-1 | b-2 | b-3 |
| --- | ---: | ---: | ---: |
| From the last answer until the crash path tells the other processors to stop | 0 to 10 ms | 12 to 34 ms | 39 to 41 ms <!-- fact: rented-2-b-1-within-stop, rented-2-b-2-within-stop, rented-2-b-3-within-stop --> |
| Until the first program of the second Linux runs | 785 ms | 800 ms | 813 ms <!-- fact: rented-2-b-1-within-linux, rented-2-b-2-within-linux, rented-2-b-3-within-linux --> |
| Until virtax's worker is told of the machines | 122 ms | 118 ms | 114 ms <!-- fact: rented-2-b-1-within-told, rented-2-b-2-within-told, rented-2-b-3-within-told --> |
| Until the server's own drives are there | 336 ms | 320 ms | 322 ms <!-- fact: rented-2-b-1-within-drives, rented-2-b-2-within-drives, rented-2-b-3-within-drives --> |
| Until the storage server is started | 11 ms | 15 ms | 9 ms <!-- fact: rented-2-b-1-within-storage, rented-2-b-2-within-storage, rented-2-b-3-within-storage --> |
| Until the network is there | 572 ms | 579 ms | 585 ms <!-- fact: rented-2-b-1-within-network, rented-2-b-2-within-network, rented-2-b-3-within-network --> |
| Until the machine goes on | 21 ms | 9 ms | 7 ms <!-- fact: rented-2-b-1-within-goes, rented-2-b-2-within-goes, rented-2-b-3-within-goes --> |
| Until its first answer is at the caller | 74 to 84 ms | 154 to 176 ms | 128 to 130 ms <!-- fact: rented-2-b-1-within-answer, rented-2-b-2-within-answer, rented-2-b-3-within-answer --> |
| Together: the silence that the judges found | 1,931 ms | 2,029 ms | 2,019 ms <!-- fact: rented-2-silence-b-1, rented-2-silence-b-2, rented-2-silence-b-3 --> |

- **The second Linux.** It is the longest line, and the files do not take it further apart. They say when its first program looked whether the other processors stand still. They do not say when that Linux began or when its kernel was up. What the crashed Linux still did after the stop is in this line too.
- **The network.** It comes back beside the drives and the storage server, and it takes longest: its own steps took 908 to 914 ms. More than half of that was the loading of the kernel modules that it needs, 493 to 501 ms. <!-- fact: rented-2-within-whole, rented-2-within-modules -->
- **The last line.** The server heard a ping again as soon as its network was there, but its answer to that ping took 91, 166 and 129 ms. What it waited for is not in the files. I think that it was the caller's hardware address: a switch passes nothing in the first moment after a card came up, so the first question for it is lost (`raise/net/src/ground.rs::ask_often`). That is from reading the code. <!-- not a result: rented-2-b-1-within-waited and those of b-2 and b-3 -->
- **Two clocks.** The caller's clock measures the silence. The steps are timed by the server's processor, whose counter runs on from one Linux into the next. The caller does not see the stop, so the first and the last line of the table give the shortest and the longest that fits. Both clocks can say when the network came back: the one by the steps, the other by the first ping that the server heard again. In all three rounds the two agree to less than 30 ms. <!-- not a result: the last lines of results/rented-2/two-seconds.txt -->
- **The cluster.** The crashes of three servers at once (`results/three-59704e324`) cannot be taken apart like this. There the test kept the start of the second kernel's console and none of the steps after it. <!-- not a result: what those files hold -->

## How long callers wait

The same server crashed three more times with de53afe1b208 (`results/rented-3`). Two callers are told here. One asks the machine that is judged, and the other a third machine, ten times a second over one connection from before the crash.

| What the callers heard nothing for | e-1 | e-2 | e-3 |
| --- | ---: | ---: | ---: |
| The caller of the judged machine | 3,367 ms | 2,036 ms | 1,860 ms <!-- fact: rented-3-silence-e-1, rented-3-silence-e-2, rented-3-silence-e-3 --> |
| The caller of the third machine | 3,430 ms | 3,450 ms | 3,401 ms <!-- fact: rented-3-old-wait-e-1, rented-3-old-wait-e-2, rented-3-old-wait-e-3 --> |

With the build before it (`results/rented-2`) the caller of the third machine waited just as long: 3,418, 3,447 and 3,441 ms. <!-- fact: rented-2-old-wait-b-1, rented-2-old-wait-b-2, rented-2-old-wait-b-3 --> The caller of the judged machine waited 1,931, 2,029 and 2,019 ms there. <!-- fact: rented-2-silence-b-1, rented-2-silence-b-2, rented-2-silence-b-3 -->

The first line of the table taken apart, by the same program as above:

| What happens | e-1 | e-2 | e-3 |
| --- | ---: | ---: | ---: |
| From the last answer until the crash path tells the other processors to stop | 205 to 252 ms | 121 to 143 ms | 0 to 12 ms <!-- fact: rented-3-e-1-within-stop, rented-3-e-2-within-stop, rented-3-e-3-within-stop --> |
| Until the first program of the second Linux runs | 838 ms | 836 ms | 817 ms <!-- fact: rented-3-e-1-within-linux, rented-3-e-2-within-linux, rented-3-e-3-within-linux --> |
| Until the machine goes on | 1,023 ms | 1,024 ms | 1,020 ms <!-- not a result: the five steps between them in two-seconds.txt, added up --> |
| Until its first answer is at the caller | 1,254 to 1,301 ms | 33 to 55 ms | 11 to 23 ms <!-- fact: rented-3-e-1-within-answer, rented-3-e-2-within-answer, rented-3-e-3-within-answer --> |
| Together: the silence that the judges found | 3,367 ms | 2,036 ms | 1,860 ms <!-- fact: rented-3-silence-e-1, rented-3-silence-e-2, rented-3-silence-e-3 --> |

- **The server was equally fast in all three.** From the stop of the processors until the machine went on it took 1,837 to 1,861 ms. <!-- not a result: two lines of the table added up -->
- **TCP makes the long waits.** It repeats a lost question after pauses that double. In e-1 the caller repeated its question 0.21, 0.42, 0.84 and 1.68 s after the last answer, and all four came to a server that was not back yet. Its next repeat, at 3.35 s, was answered. The third machine's caller has one question open at a time. I think that its waits ended in the same way, but its packets were not recorded. <!-- not a result: read out of packets.pcap of e-1 -->
- **Before the stop.** In e-1 and e-2 the caller got no more answers for a tenth or two of a second before the processors were told to stop. I read from the times that this was most likely the processor that crashed. It first writes its last words to the serial console, and what it had to do for the machine's packets waits. I did not look for it in the server. <!-- not a result: read from the times of packets and pings -->

**Over the 100 crashes** of the same server (`results/rented-4`) the caller of the judged machine heard nothing for 1,842 to 3,535 ms, and in half of them for 2,121.5 ms or less. <!-- fact: rented-4-went-on-after-100, rented-4-silent-after-100, rented-4-silent-half-after-100 -->
In 10 of 100 it was more than three seconds. <!-- fact: rented-4-over-three --> The machine was not away for longer in those: by the packets it was sending again after 1.84 to 2.43 s in all of them. <!-- fact: rented-4-again --> What took longer was TCP, as in e-1: an open question had not reached the machine before the crash. The caller's TCP sent it five times in vain, and the sixth time only after 3.1 to 3.5 s. <!-- not a result: read out of the packets, repeats.txt of that folder --> Repeats that come too early are not the reason by themselves, because 51 of the 90 other rounds have them too: there the machine already had the question, and answered it as soon as it was back. <!-- not a result: read out of the packets, repeats.txt of that folder --> [Its page](../results/rented-4/README.md#why-ten-rounds-were-silent-for-longer) has all three kinds, and what is not known.

## The same steps with newer builds

The 100-round build, `de53afe1b208`, loaded the driver of each network card and waited until the driver had found its card. From commit 8d8d5e18c on Linux looked for the cards beside everything else. Two rows of crashes on rented servers of the same kind show what that gave: [`results/rented-7`](../results/rented-7/README.md) with the build daaf1fff1e64, and [eight crashes](../results/rented-8/README.md) with 16489dd1d84f. The build that I hand in, 969a6ec05115, waits for each card again, one port after the other, because of [a fault in a card's driver](LIMITS.md#a-fault-in-the-driver-ice). Its column has the 20 crashes of [`results/rented-11`](../results/rented-11/README.md), under load. The three are lab commits, not public under these ids ([their ids here](COMMITS.md)). The times count from when the crash path told the other processors to stop. Each cell has the least and the most. <!-- not a result: how many crashes that page has, which counts them itself -->

| What happens | 59704e324c85, 3 crashes | de53afe1b208, 3 crashes | daaf1fff1e64, 6 crashes | 16489dd1d84f, 8 crashes | 969a6ec05115, 20 crashes <!-- not a result: how many crashes each column has --> |
| --- | ---: | ---: | ---: | ---: | ---: |
| The network is there | 1,826 to 1,843 ms | 1,829 to 1,852 ms | 1,556 to 1,684 ms | 1,491 to 2,156 ms | 1,759 to 1,961 ms <!-- not a result: added up from what tests/rounds/two_seconds.py prints, and printed by row_waits.py --> |
| The machine goes on | 1,841 to 1,850 ms | 1,837 to 1,861 ms | 1,584 to 1,713 ms | 1,522 to 2,184 ms | 1,789 to 1,995 ms <!-- not a result: added up from what tests/rounds/two_seconds.py prints, and printed by row_waits.py --> |
| The network's own steps, together | 908 to 914 ms | 894 to 923 ms | 552 to 585 ms | 562 to 597 ms | 820 to 854 ms <!-- not a result: printed by two_seconds.py and row_waits.py of tests/rounds --> |
| Of them, the loading of kernel modules | 493 to 501 ms | 491 to 501 ms | 32 to 37 ms | 31 to 36 ms | 477 to 506 ms <!-- not a result: printed by two_seconds.py and row_waits.py of tests/rounds --> |

- **The build that I hand in is slower again.** The ports in turn bring its machines back 0.31 s later: in the middle 1,900 ms after the stop of the other processors, against 1,590, by the server's own count, in the trial before it, with both ports at once and the same load (10 crashes; an eleventh was lost). The network took 502 ms after the storage server had started, against 108. The caller that asks can hear it much later still. A likely explanation: it sends its question again by itself, its try at about 2.0 s often comes too early, and the next one is at about 3.9 s. Why the clock of these tries began earlier at 11 of the 20 crashes is not known. In all, callers waited 1.9 to 4.0 seconds ([the trial](../results/rented-11/README.md#what-the-ports-in-turn-cost)). When the server died in [five other ways](../results/rented-12/README.md#the-silence-is-longer-than-with-the-build-before), the one who asks waited 2,197 ms in the middle without the hangs, against 2,054 with the build before (19 crashes; the round that is not held is left out). The ports in turn are a possible cause: this build has two more changes. <!-- not a result: the middles and waits of 20 crashes and of 20 more, counted on those pages --> On a third server it was up to 14.7 s after a first crash, for [another reason](../results/rented-13/README.md#why-the-first-silence-is-longer-here). <!-- fact: rented-13-first-asks-s -->
- **The look for the cards took 295 to 336 ms in the two builds that did it beside other steps.** Those steps ran beside it. So the network's own steps became about 0.35 s shorter, and not the 0.46 s of the loading. <!-- not a result: printed by tests/rounds/row_waits.py -->
- **One of the eight was slower.** In seven of them the machine went on after 1,736 ms at most, and in the second one after 2,184 ms. That time was lost before the worker was told of the machine. I don't know why. <!-- not a result: printed by tests/rounds/row_waits.py -->
- **What the caller's own TCP makes of it.** The packets of both rows show when its Linux sent the waiting question again: about 1.7 s after the last answer, and then at about 3.4 s. In 11 of the 14 crashes the repeat at 1.7 s was answered, 20 to 325 ms later. In the other three the answer came right after the next repeat, so those callers waited 3,361 to 3,401 ms. <!-- not a result: printed by tests/rounds/row_waits.py -->
- **In two of these three the network came back after the repeat at 1.7 s.** In the third, the first crash of `results/rented-7`, I can't tell. The steps count from the stop of the processors, and the row's files do not say how long after the last answer that was. <!-- not a result: read off the two clocks that row_waits.py prints -->
- **This does not show that long waits are rarer now.** Here it was 3 of 14, and 10 of 100 with the 100-round build, whose callers asked in another way. <!-- not a result: two counts from above that are not compared -->

`python3 tests/rounds/row_waits.py results/rented-7/row` prints this for the six crashes, and it reads the eight in `results/rented-8/row` the same way. <!-- not a result: where the files are -->

## The first crash of a virtual server

Four uncounted crashes of virtual servers with the build de53afe1b208, all on one computer ([their files](../results/first-crash/README.md)):

| Crash in the life of its QEMU | Free memory of the computer | The caller heard nothing for | The worker was told of the machines after | From the storage server to the network | QEMU's memory grew by |
| --- | ---: | ---: | ---: | ---: | ---: |
| first | 24 GiB | 1.981 s | 557 ms | 1,320 ms | 2,156 MiB | <!-- not a result: uncounted crashes, tests/rounds/test_first_crash.py -->
| second | 23 GiB | 1.678 s | 741 ms | 824 ms | 509 MiB | <!-- not a result: uncounted crashes, tests/rounds/test_first_crash.py -->
| third | 23 GiB | 1.780 and 1.276 s | 557 ms | 565 ms | 229 MiB | <!-- not a result: uncounted crashes, tests/rounds/test_first_crash.py -->
| first of another one | 16 GiB | 2.120 s | 1,142 ms | 656 ms | 2,432 MiB | <!-- not a result: uncounted crashes, tests/rounds/test_first_crash.py -->

In the round of its first crash a virtual server's QEMU made the computer under it find 2.1 and 2.4 GiB of memory, and in later ones 0.2 and 0.5 GiB. This does not explain the rounds that took about 3 s. <!-- not a result: uncounted crashes, tests/rounds/test_first_crash.py -->

In 3 of 3 series whose files have both, the first crash of a QEMU took longer than each later one ([all three](../results/first-crash/README.md#the-first-crash-against-the-later-ones-of-the-same-series)). <!-- fact: first-crash-longest --> I don't know why. The second round of [the hundred](../results/hundred/README.md) was such a first crash. Its callers heard nothing for 2.937 s and 3.057 s, and in the 99 others for 2.046 s at most. <!-- fact: first-crash-hundred-s, first-crash-hundred-later-s -->

## What the table of virtual servers leaves out

- Both columns are virtual servers with processors by AMD, and the crash is a panic of the server's Linux that I ordered with `sysrq`.
- Two programs measured them, both from outside and over connections through `vx port`. The left one had one machine on the server, the right one twelve.
- The judges look at one machine of the twelve. The other eleven went on too, but only a simple listener heard them.
- The writes are the ones that the machine had confirmed to the caller when the panic was seen on the server's console. The program on the left writes nothing to a disk, so its cell comes from three other crashes of virtax v0.1.19 alone, made and judged by the programs on the right: `results/witness-checks`. That virtax alone loses such writes is its documented design. <!-- fact: control-plain-confirmed-before-on-disk, vx-confirmed-before-on-disk-qemu-00354d0e-00354d0e -->
- On the right the servers were newly installed and crashed once. My test loaded the second Linux there, from the parts that the installer brings, and not the installer's own service.
- "Kept" means that the open connections answered for another 4.1 to 6.3 s after the machine was back. Then the round ended. <!-- fact: watched-vx-s -->
- The dash means not measured: the program on the right opens a new connection only when the old ones are done, so it does not show how soon one is answered.
- Before the five came 40 trial crashes while my programs were still being changed, and 9 of them did not pass, three with a fault that I had planted. The list of them is kept, their raw files are not: [`results/vx/orders.txt`](../results/vx/orders.txt). <!-- not a result: counts of results/vx/orders.txt -->

The round `results/plain-0.1.19-calm`, without a crash, kept all three: so it is the crash that takes them. <!-- not a result: one round without a crash -->

<!-- made by tests/rounds/arms.py readme -->

With virtax v0.1.18, which came before and is not counted in that table: connection reset, silent, machine starts anew, value gone; seconds until it answers a new connection: 19.6 to 269.4; rounds counted: 17.

<!-- end of what arms.py made -->

That line says silent where the old connection got neither an answer nor a reset for two minutes or longer, although the new Linux had answered a new one. <!-- not a result: what a word in the table means -->

## The cluster: the writes, and the age of the machines

| After the crash | Three runs with 59704e324c85 | Three runs with 00354d0e3820 | Three runs of virtax v0.1.19 alone |
| --- | ---: | ---: | ---: |
| Those of them that were confirmed before the order to crash was given | 1,282 of 1,282 | 1,282 of 1,282 | 0 of 1,337 <!-- fact: three-59704e324-all-confirmed-before-order-on-disk, cluster-ours-confirmed-before-order-on-disk, cluster-plain-old-confirmed-before-order-on-disk --> |

From the first of these writes until the panic was seen on the console of the machine's server it was 3.5 s at the longest. <!-- fact: three-59704e324-all-wrote-s, cluster-ours-wrote-s, cluster-plain-old-wrote-s -->
What virtax alone had written earlier was there: the marker that each machine wrote when it started was on 24 of 24 disks. <!-- fact: cluster-plain-old-marker-kept -->
The machines were 141.9 s old by then. In another kind of run they were 21.5 s old, and it was on 0 of 24: `docs/CLUSTER-TEST.md` says why (middle values). <!-- fact: cluster-plain-old-machine-age-s, cluster-plain-young-machine-age-s, cluster-plain-young-marker-kept -->

## The cluster: how long the callers waited

| | With 59704e324c85 | With 00354d0e3820, before it |
| --- | --- | --- |
| The whole cluster crashes | 2.7 to 5.6 s, 3.3 in the middle | 1.4 to 2.3 s, 1.6 in the middle <!-- fact: three-59704e324-all-silent-s, cluster-ours-silent-s --> |
| One server alone crashes | 3.3 to 5.2 s, 3.8 in the middle | 1.3 to 2.4 s, 2.2 in the middle <!-- fact: three-59704e324-one-silent-s, one-of-three-ours-silent-s --> |
| The computer under the servers | AMD EPYC 4345P, 4 of its 8 cores | AMD EPYC 4245P, all 6 cores |

It seems to be the computer and not the build: on the computer of the later one the older build waited as long, in two uncounted runs of each (`results/two-builds`). `docs/CLUSTER-TEST.md` says how a silence and the middle are taken.

## The ten jobs on computers of GitHub

Each was `./try --yes` from nothing, with virtax v0.1.18 alone, and each ended with a whole round. <!-- fact: try-public-ended -->
A job took between 4.2 and 13.3 minutes. The workflow needs no secret and no right but to read. <!-- fact: try-public-shortest, try-public-longest -->
They recorded the packets and the console besides, to see why some old connections get no word after the crash. So they are not counted in the table of [EARLIER-BUILDS.md](EARLIER-BUILDS.md#on-virtual-servers).

## The crashes with my build on computers of GitHub

`results/github-ours/all-rounds.txt` lists all 33, in five runs and with one build. After 21 of 22 judged crashes the machine and its caller's connection went on. One round is LOST: the machine went on there too, but the connection did not. Eleven have no verdict. <!-- fact: ours-public-carried-on, ours-public-lost, ours-public-not-judged -->
In 20 of 21 rounds that carried on I asked that connection only until 8.9 to 18.8 s after the crash, so a loss as late as this one would not have shown there. <!-- fact: ours-public-asked-shorter, ours-public-last-answer-shortest, ours-public-asked-shorter-longest -->
The files of the first five and of the lost one are in `results/github-ours`. Those of the others are only in the public runs, where GitHub keeps them until 7 January 2027. One round of 31 December with the build that I hand in is not among the 33: it is in [`results/github-both-halves`](../results/github-both-halves/README.md). <!-- not a result: one round, no count -->
A longer series with that build is in [`results/github-long`](../results/github-long/README.md): each first caller was asked for at least 600 s after the crash. <!-- not a result: what the plan of the series says --> After 64 of 64 judged crashes the machine and that connection went on, 54 of 118 rounds have no verdict, and 0 of the 46 on an AMD EPYC 7763 were judged. <!-- fact: github-long-went-on, github-long-no-verdict, github-long-7763-judged -->
On an AMD EPYC 7763 no machine answered within a quarter of an hour in 3 of 10 rounds, and in 2 of 10 it fell silent before a crash was ordered. So the workflow plays only the half with virtax alone on that processor, as it does on one by Intel, unless I ask it for my half alone. <!-- fact: ours-public-7763-no-machine, ours-public-7763-silent-before -->

## On a boxd machine

On 27 December 2026 I ran `./try` from a fresh clone on a new boxd machine with 8 processors and 32 GiB of memory. Its kernel was 6.18.0-boxd6. No build of mine was published on that day, so only the half with virtax v0.1.19 alone ran. It took 4 minutes and 34 seconds, after 17 seconds for the line that installs what is missing, and ended with exit code 0. This was one run. It is counted nowhere, and its files are not in this repository. <!-- not a result: one uncounted run, with the times that ./try printed -->

On 24 December 2026, with virtax v0.1.18 alone, all steps took 393 seconds there from nothing. <!-- fact: try-from-nothing-3 --> Most of that goes into making the server, which is done once.

## Try it

Use x86-64 Linux with KVM. On Intel, only the test with virtax alone runs.

```sh
git clone https://github.com/StephenSook/as-you-were.git && cd as-you-were && ./try
```

`./try` talks to a machine from outside its virtual server, then makes the server's Linux panic. It runs virtax v0.1.19 first. Then it loads [the build that I hand in](https://github.com/StephenSook/as-you-were/releases/tag/build-969a6ec05115), 47 MB, repeats the test with that one and prints both results. <!-- not a result: the length of a file, in tests/qemu/release.txt -->

On x86-64 Linux with KVM, 9.4 GB of free memory and 11 GB of free disk. The half with my build needs an AMD processor: on Intel only the half with virtax alone runs. <!-- not a result: what ./try asks for, as docs/NUMBERS.md says --> If something is missing, `./try` shows one line that installs QEMU and adds you to the group `kvm`, and asks before it runs that line: `Shall I run it now? [Y/n]`. The counts below need no server. [What it does and what it needs](#try-it) | [On a boxd machine](#on-a-boxd-machine) | [Install on your server](INSTALL.md) | [Server console](pictures/README.md#console)

For virtax alone, run `./try plain` instead. It asks for 5 GB of memory and 8 GB of disk. <!-- not a result: estimates rounded up -->

`./try forget` removes the servers and lists [what stays](NUMBERS.md#what-try-forget-leaves).

In a fork, enable **Actions**, choose **try**, then **Run workflow**. It uses no secrets. On 31 December 2026 I ran it so from a fork, three times with the form as it is. The half with my build needs an AMD processor, and GitHub chooses the computer. In none of the three did the job `try` get one on which it plays my half, so it played virtax v0.1.19 alone: <!-- not a result: what the logs of GitHub say -->

- [Run 53007547640](https://github.com/as-you-were-fork/as-you-were/actions/runs/53007547640), on an AMD EPYC 7763: no result. The log says "the machine was silent before the crash already". <!-- not a result: what a log of GitHub says -->
- [Run 53010389682](https://github.com/as-you-were-fork/as-you-were/actions/runs/53010389682), on an Intel Xeon 6975P-C: the machine lost everything. Its connection was reset, it was started anew, and the value in its memory was gone. The run is red all the same, because two jobs for a Mac got no computer from GitHub. <!-- not a result: what a log of GitHub says -->
- [Run 53017348788](https://github.com/as-you-were-fork/as-you-were/actions/runs/53017348788), on an Intel Xeon Platinum 8573C: the same loss, and every job is green. That one had [a change](https://github.com/StephenSook/as-you-were/pull/111) that leaves the jobs for a Mac out in a fork, and `main` has it now. <!-- not a result: what a log of GitHub says -->

**To get my half from a fork, ask for more than one computer.** In the form put `600` into the first field (`ask`) and `[1,2,3,4,5]` into the second (`computers`), and leave the third (`at_once`) as it is. Each number is a computer of its own, and each is a new draw. Then only my half is played, one round on each, and the first caller is asked for 600 s after the crash. <!-- not a result: what the form asks for --> I have played this form on this repository and not from a fork, on 200 computers ([the series](../results/github-long/README.md)). <!-- not a result: the length of that series, on its page --> There 54 of 118 rounds have no verdict. <!-- fact: github-long-no-verdict -->

| The processor | Computers | What came |
| --- | ---: | --- |
| AMD EPYC 9V45 or 9V74 | 72 | 64 crashes were judged, and after all 64 the machine went on. 8 rounds have no verdict <!-- not a result: two rows of the table on that page, added --> |
| AMD EPYC 7763 | 46 | 0 of 46 rounds were judged. All of them are without a verdict, and such a job is red <!-- fact: github-long-7763-judged --> |
| Intel | 82 | My half was not played. Such a job is green and says `not played` <!-- fact: github-long-not-played --> |

**On this repository** both halves ran on 31 December 2026 ([run 52880081522](https://github.com/StephenSook/as-you-were/actions/runs/52880081522)), one round each on an AMD EPYC 9V45: with virtax v0.1.19 alone the machine lost everything, and with the build that I hand in it went on, on the same connection. That took 5:07 and 4:16 minutes. The files are in [`results/github-both-halves`](../results/github-both-halves/README.md), because GitHub deletes them on 14 January. Two runs before it got an Intel processor and played virtax alone, [the first](https://github.com/StephenSook/as-you-were/actions/runs/52361907869) before my build was published, and [the second](https://github.com/StephenSook/as-you-were/actions/runs/52852826052) after it. My build runs there only on an AMD processor that it was tried on. On an AMD EPYC 7763 the workflow leaves it out, unless `ask` is filled in, because a machine of it is often not there in time ([why](LIMITS.md#what-try-does-and-does-not-show)). The rounds of an earlier build of mine on such computers, the lost one too, are in [`results/github-ours`](../results/github-ours/README.md). <!-- not a result: what a log of GitHub says -->

### What should be the same in your run, and what will differ

`./try` plays one crash with virtax v0.1.19 alone and one with the build that I hand in. The words in backquotes are those of `./try check`.

| | This should be the same | This will differ |
| --- | --- | --- |
| The half with virtax alone | `lost everything`: the machine starts anew, and the value that was only in its memory is gone. The open connection is reset or falls silent | How long a new connection waits for its answer. In [one run on GitHub](../results/github-both-halves/README.md) it was 37.4 s after the order to crash <!-- not a result: one round, held by tests/rounds/test_judge.py --> |
| The half with my build | `carried on`: the same machine goes on with that value and on the same connection, and it has counted each question once | The longest silence on that connection. It was 2.8 s in that run. Callers waited 1.9 to 4.0 s in [the trial](../results/rented-11/README.md#the-rounds) on a real server <!-- not a result: one round, and the shortest and the longest of 20 crashes, rounded --> |
| Which halves run | The one with virtax alone, always. Mine needs an AMD processor. On Intel it is left out, and `./try` says why | Mine may get no verdict on a slow computer. On an AMD EPYC 7763 of GitHub 0 of 46 rounds had one, <!-- fact: github-long-7763-judged --> so the workflow leaves my half out there |
| The time | | With virtax alone 4.2 to 13.3 minutes in [ten jobs on GitHub](#the-ten-jobs-on-computers-of-github). <!-- fact: try-public-shortest, try-public-longest --> In the one run of both halves it was 5:07 minutes with virtax alone and 4:16 with my build <!-- not a result: one round of each, held by tests/rounds/test_judge.py --> |
| The code at the end | 0 | 2 or 3 is no result, and 1 is a half that did not come out so. On GitHub both can come with virtax alone too ([what was seen](LIMITS.md#what-try-does-and-does-not-show)) |

## Count the crashes again

Without a server, count crashes again from their saved files, on any computer with Python 3.12. Each of these counts takes some seconds. First the build that I hand in, out of the raw files: the ten rounds of its trial, two crashes in each. This is one of the three counting programs. [`counted.py`](../results/rented-11/counted.py) beside the rounds asks it as well, and reads what the other two wrote down. The one here ends with `HELD`. How many rounds there have to be it reads from the plan, and when one is missing it counts nothing and ends with 2: <!-- not a result: what the command counts -->

```sh
python3 tests/hundred/rounds.py results/rented-11
```

Then its 25 crashes in five other ways. It asks the second counter once more of the raw files and reads what the other two wrote down after each round. 23 lines say `held`, and two say `not held`: <!-- not a result: what the command counts -->

```sh
python3 results/rented-12/counted.py
```

And its 50 rounds of two crashes on a third server, with the program of the first ones. It ends with `HELD`: <!-- not a result: what the command counts -->

```sh
python3 tests/hundred/rounds.py results/rented-13
```

Then the build right before it and its eight crashes in a row, out of the raw files alone. It ends with `HELD`: <!-- not a result: what the command counts -->

```sh
python3 tests/hundred/count.py results/rented-8/row
```

`count.py` alone says `HELD` of a trial without a crash too. So read its line `The servers panicked 8 times`, and how often the machine looked at its memory, here 703 times. `rounds.py` asks for both itself. <!-- not a result: what the command prints, held by tests/rounds/test_claimed.py -->

Then the 100 crashes of the rented server, out of what both counting programs and my other checks wrote down: <!-- not a result: what the command counts -->

```sh
python3 results/rented-4/count.py
```

| Look for | It means |
| --- | --- |
| `h-001 disk: whole, silent for 1900 ms` | The first crash, while another machine wrote to its disk. The machine went on, everything else that was checked was right too, and its caller heard nothing for 1,900 ms. <!-- fact: rented-4-silence-h-001 --> |
| `  silent for 1842 to 3535 ms, half of them for 2121.5 ms or less` | The caller heard nothing for 1,842 to 3,535 ms, and in half of the crashes for 2,121.5 ms or less. <!-- fact: rented-4-silent-after-100, rented-4-silent-half-after-100 --> |
| `  eight: 25 of 25 went on` | In 25 of the crashes eight machines ran at once. The one that is counted went on after each of these. <!-- fact: rented-4-eight-after-100 --> |

Then eight earlier rounds, with a [third count](../tests/second-count/README.md) that reads the saved packets and answers itself. Three are with my build `59704e324c85`, two with that build and a part left out, and three with virtax alone: <!-- not a result: what the command counts -->

```sh
python3 tests/second-count/count.py --table
```

## The other ways to call `./try`

`./try plain` runs the half with virtax alone, and `./try ours` the one with my build. On a computer that cannot run it, `./try` prints how to rent one that can.

`./try check` counts these again from their raw files, also on a Mac or on Windows: the rounds of `./try` that are kept in `results/`, the table of virtual servers, the eight crashes of the first rented server, and the series of the build that I hand in ([`rented-11`](../results/rented-11/README.md), [`-12`](../results/rented-12/README.md), [`-13`](../results/rented-13/README.md) and [`-15`](../results/rented-15/README.md)). The other rounds have a command on their own pages. For the right column of the table of virtual servers it needs Linux, Python 3.12 and Go, and where one of them is missing it says that those crashes were not counted again. <!-- not a result: what the program asks for -->

## What `./try forget` leaves

Once the last server and its disk are gone, `./try forget` removes `key`, `key.pub` and `*.session`. It removes only regular files in the state folder. It leaves links and files in subfolders alone.

The state folder keeps the `try-*` and `ours-*` folders and logs, `repair-*.log`, `times.json` and `repaired.json`. The cache keeps the files that `./try` loaded. The command lists what stays in the state folder and prints one line to remove both folders.

Packages that `./try` installed and membership it added in the `kvm` group stay too. It prints the commands to undo those changes.

## Small rounds that no table names

- [What the callers of a machine that cannot come back are told](../results/left/README.md): the other end of its connections got a reset and did not wait for ever. The first round there is WRONG, because the test expected something that my own rules do not say, and it stays in the folder.
- [A crash right after virtax's worker was started again](../results/new-worker/README.md): one crash, and the machine went on. It says that this can go well, and not how often.
