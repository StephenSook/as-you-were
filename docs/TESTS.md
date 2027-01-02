# What the rounds showed

[Count the rented server's crashes again](../tests/second-count/README.md) or look up [which build ran each test](NUMBERS.md#which-build-each-one-is-from). [CLAIMS.md](../CLAIMS.md) links each main claim to its code, test and result. The [results index](../results/README.md) lists the raw files.

## The rented server

I rented a server and made its Linux panic, and later a second and a third one, while a caller on another server talked to a machine on it.

I published the [plan](../results/rented-2/before.md) before I ordered any crash. I used the same three seeds for my build and for virtax alone. The judges followed one machine. They checked its memory, its open connections and the writes confirmed before the panic. <!-- not a result: test setup -->

| What ran | Machine went on | What changed |
| --- | --- | --- |
| [The build that I hand in, a crash and then a second one with no restart in between](../results/rented-11/README.md) | 20 of 20, in 10 of 10 rounds <!-- fact: rented-11-crashes-held, rented-11-rounds-held --> | A trial and no counted series. Two machines, under load. |
| [The build that I hand in, dying in five other ways](../results/rented-12/README.md) | 23 of 25 <!-- not a result: counted on its own page --> | The two others are hangs. The machines went on, but one of my three counters could not tell. |
| [The build that I hand in on a third server, a crash and then a second one, fifty times](../results/rented-13/README.md) | 100 of 100, in 50 of 50 rounds <!-- fact: rented-13-crashes-held, rented-13-rounds-held --> | Callers waited for longer after a first crash: up to 14,692 ms, because of a USB controller. <!-- fact: rented-13-first-asks --> No stuck interrupt came, so it shows nothing about that repair. |
| [The same, five times, after that server got a new system and the public pages alone had set it up](../results/rented-15/README.md) | 10 of 10, in 5 of 5 rounds <!-- fact: rented-15-crashes-held, rented-15-rounds-held --> | The pages were followed as written before it. Five rounds show little by themselves: the true share can still be 48 of 100. <!-- not a result: calculated on that page --> |
| [The same crash of that server for a machine that is kept, and for one beside it that is not](../results/rented-13/README.md#part-4-the-same-crash-with-and-without-the-keeping) | The kept one in 3 of 3, the other one in none <!-- fact: rented-13-both-kept, rented-13-both-plain --> | A Postgres in each. The kept one went on with its open transaction, silent for 14.3 to 14.4 s. The other one started anew from its disk, and a new connection was answered after 29.4 to 29.5 s. <!-- fact: rented-13-both-kept-silent, rented-13-both-plain-new --> |
| [The build before it, eight crashes in a row](../results/rented-8/README.md) | 8 of 8 <!-- fact: rented-8-row-held --> | No restart in between. |
| [The same build, 100 in a row under load](../results/rented-9/README.md) | **LOST** at the second <!-- not a result: counted on its own page --> | The next second Linux stopped in its own start. |
| [The same build, dying in five other ways](../results/rented-10/README.md) | 24 of 25 <!-- not a result: counted on its own page --> | My own test stopped one round too early. |
| [The 100-round build, de53afe1b208](../results/rented-3/README.md) | 3 of 3 <!-- fact: rented-3-went-on-metal-de53afe1-de53afe1 --> | The caller kept its connection. Other seeds, one day later. |
| [The 100-round build again, under four loads](../results/rented-4/README.md) | 100 of 100 <!-- fact: rented-4-went-on-after-100 --> | The caller kept its connection. I restarted the server before each panic. |
| [As You Were, build 59704e324c85](../results/rented-2/README.md) | 3 of 3 <!-- fact: rented-2-went-on-metal-59704e32-59704e32 --> | The caller kept its connection. |
| [virtax v0.1.19 alone](../results/rented-controls-2/README.md) | 0 of 3 <!-- fact: rented-controls-2-went-on-metal-plain-59704e32 --> | The machine started again from disk. The caller needed a new connection. |
| [My build with a part missing](../results/rented-controls-2/README.md) | 0 of 2 <!-- fact: rented-controls-2-went-on-metal-59704e32-59704e32 --> | I left out the kept disk once and the record of the processors once. `raise status` warned me before both crashes. |
| [Earlier build 35828c8be2ca](../results/rented-1/README.md) | 3 of 3 <!-- fact: rented-1-went-on-metal-35828c8b-35828c8b --> | One machine on the server. |

The rows of the build that I hand in (rented-11, 12, 13 and 15) are held only when my three counting programs agree: [`tests/hundred/`](../tests/hundred/), [`tests/second-count/`](../tests/second-count/) and [`tests/hundred-count/`](../tests/hundred-count/), the third one written without sight of the other two. Its `count.py` has the SHA-256 that `what.txt` of rented-11, 12 and 13 records, and each round keeps its word in `third-count.txt`. All three are mine, and all three read the recordings of the same two callers, so a fault in those recordings would reach all three. <!-- not a result: which programs count, held by what.txt of each series -->

My script stopped the [initial control](../results/rented-controls-2/README.md) before the order to crash. I ran it again with the same seed. The log shows both starts. My plan says of a control that ends because of my own script that it is not replaced. That page says why I played this one all the same: no order to crash had been written yet.

The [table of that server](EARLIER-BUILDS.md#on-a-real-server) counts the writes that were confirmed when the panic showed on the server's console. The [second count](../tests/second-count/README.md), a program of mine written apart from both judges, compares the final file length with the blocks expected for the whole round. The counts agree on which machines went on.

On a machine beside the judged one, an old connection [kept answering for ten minutes](../results/rented-2/README.md) after the crash in all three runs. It did so again in [the three runs](../results/rented-3/README.md) with the 100-round build. I did not count that machine. <!-- not a result: old.txt of the rounds in results/rented-2 and results/rented-3 -->

### A hundred crashes with the 100-round build

That build then went through [100 more panics](../results/rented-4/README.md) of that server, under four loads: idle, network traffic, disk writes, and six more machines. [The plan](../results/rented-4/before.md) was public before the first one. The judged machine went on in 100 of 100. All 75,860 writes that it had confirmed when the panic showed on the server's console were on the disk. The caller heard nothing for 1,842 to 3,535 ms. <!-- fact: rented-4-went-on-after-100, rented-4-confirmed-before-on-disk-metal-de53afe1-de53afe1, rented-4-silent-after-100 -->

If the 100 rounds are independent and each has the same chance, the true share for such crashes is at least 96.3%, <!-- fact: rented-4-least-after-100 --> with 95% confidence (Clopper-Pearson, two-sided). <!-- not a result: the level of that interval --> The rounds cannot show that they are: it was one server, crashed again and again, under four loads. The bound is about this server, this build, these loads and panics that are ordered like these. I restarted the server before each panic and made new, small machines, so nothing here was old. No control with virtax alone ran beside the 100-round build. The three above ran beside the build before it.

My [third count](../results/rented-4/README.md#a-third-count-and-seven-rounds-that-it-does-not-decide) says `WENT ON` for 93 of these rounds and `NOT KNOWN` for 7. It says of none that the machine began anew. <!-- not a result: second-count.txt, a count beside the judges -->

### How I counted the crashes

I published the [plan](../results/rented-2/before.md) before the first panic and show all eight runs: three with my build, three with virtax alone and the same three seeds, and two with a part of mine left out. With virtax alone I ordered the panic 4 to 7 s after the caller started. The judged machine wrote each number to disk and answered a caller on another server. <!-- fact: rented-controls-2-short-s -->

I left out the kept disk once and the processor record once. `raise status` warned me before both panics. The machine resumed in [0 of 2 controls](../results/rented-controls-2/README.md). <!-- fact: rented-controls-2-went-on-metal-59704e32-59704e32 -->

**Count again** from the raw files, on [any computer](NUMBERS.md#the-other-ways-to-call-try) with Git and Python:

```sh
git clone https://github.com/StephenSook/as-you-were.git && cd as-you-were && ./try check
```

For just the eight crashes in this comparison, run `python3 tests/second-count/count.py --table` in the same folder. <!-- not a result: rounds listed in tests/second-count/README.md -->

Two judges, one in Python and one in Go, agreed on which machines resumed. So did a [third count](../tests/second-count/README.md), written without sight of either. It counts blocks for the whole round. The table counts writes confirmed before the panic. Both judges and the third count are programs of mine, so none of them is an outside check.

**What the counts of [`rented-10`](../results/rented-10/README.md), [`-11`](../results/rented-11/README.md), [`-12`](../results/rented-12/README.md), [`-13`](../results/rented-13/README.md) and [`-15`](../results/rented-15/README.md) ask of a round's files, and what they cannot see.** A round is held only when its files fit one another: both connections by their ports, the start of the machine and of its program, the silences at each crash, the time between two crashes, the machines on the console, the times and counts of the loaded machine, and the time at which the series says that the round was played. No two rounds may have the same file. So a file of another round is seen. Somebody who writes all records of a round anew, so that they agree, is not seen: files alone cannot show that. What stands against it is the public history of this repository, where each later change of a file shows. <!-- not a result: what tests/hundred/rounds.py asks, held by tests/rounds/test_claimed.py -->

### What I timed

The second Linux was running its startup program 785 to 813 ms after the order to stop the processors. The drives, network and machine came back in another 1,037 to 1,062 ms. [Where the time went in each run](NUMBERS.md#what-is-in-the-two-seconds-of-silence). <!-- fact: rented-2-within-linux, rented-2-within-back -->

I timed a CPUID exit and return [without a crash](../results/rented-cost-1/README.md). The median in my initial measurement was 1.54 microseconds, compared with 1.45 microseconds for virtax alone. <!-- fact: rented-cost-1-exit-before-us, rented-cost-1-exit-makers-us -->

### Eight machines at once

I crashed the server four times while the machines counted hardware breakpoints. [32 of 32 machines went on](../results/rented-traps-1/README.md). In the runs without a planted fault, 24 of 24 missed no breakpoint. <!-- fact: rented-traps-1-went-on, rented-traps-1-whole -->

With the 100-round build I did this [once more](../results/rented-traps-2/README.md): 8 of 8 went on, and 8 of 8 missed no breakpoint. <!-- fact: rented-traps-2-went-on, rented-traps-2-whole -->

In the last of the four runs I left out four writes in one machine on purpose. The test found those four and nothing else. <!-- not a result: planted omissions in results/rented-traps-1 -->

## Virtual servers

### A cluster of three

A fourth server held the shared storage and stayed up. The [runs with the build 59704e324c85](../results/three-59704e324/README.md) used a different computer from the earlier runs and their controls. Each of my builds had three runs of each kind. The table counts machines on the servers that panicked. <!-- not a result: cluster test setup -->

| What crashed | Build 59704e324c85 | Earlier build 00354d0e3820 | virtax v0.1.19 alone |
| --- | --- | --- | --- |
| [All three within one second](CLUSTER-TEST.md#with-my-build-what-the-crash-does) | 24 of 24 | 24 of 24 | 0 of 24 <!-- fact: three-59704e324-all-went-on, cluster-ours-went-on, cluster-plain-old-went-on --> |
| [One of the three](CLUSTER-TEST.md#when-one-server-crashes-and-the-others-stay-up) | 12 of 12 | 12 of 12 | 0 of 4 in one run <!-- fact: three-59704e324-one-went-on, one-of-three-ours-went-on, one-of-three-plain-went-on --> |

When one server crashed with the build 59704e324c85, the other worker's machines answered 2,098 of 2,098 questions. The slowest answer took 128 ms. <!-- fact: three-59704e324-one-beside-answered, three-59704e324-one-beside-slowest-ms -->

When all three crashed, the caller waited longer with that build. The silence was 2.7 to 5.6 s, with 3.3 in the middle. Earlier it was 1.4 to 2.3 s, with 1.6 in the middle. <!-- fact: three-59704e324-all-silent-s, cluster-ours-silent-s -->

The computer may explain the difference. On the same computer the older build waited as long in [two uncounted runs of each build](CLUSTER-TEST.md). <!-- not a result: uncounted runs -->

### Other tests

| Test | With As You Were | Control |
| --- | --- | --- |
| [Open sessions](../results/stock/) of `psql`, `redis-cli` and `curl` | All three went on after 3 of 3 crashes with build 35828c8be2ca <!-- fact: stock-went-on-ours --> | virtax v0.1.19 alone, 0 of 3 <!-- fact: stock-went-on-plain --> |
| [A small Kubernetes](../results/k3s/README.md) (K3s) in two machines of the server that crashes | The open sessions of its users went on in 3 of 3 rounds with build de53afe1b, and Kubernetes saw no change of a node or a pod in 3 of 3. <!-- fact: k3s-went-on-ours, k3s-kubernetes-saw-nothing-ours --> | virtax v0.1.19 alone, 0 of 3 and 0 of 3. Kubernetes got well by itself, but what was open or in memory was gone. <!-- fact: k3s-went-on-plain, k3s-kubernetes-saw-nothing-plain --> |
| [A processor hangs](../results/ways-to-die/) | Linux's watchdog turned the hang into a panic after about half a minute. In two runs with build 00354d0e3820, 8 of 8 machines went on. The longest silence was 31.6 s. <!-- fact: ways-to-die-ours-hang-went-on, ways-to-die-ours-hang-silent-s --> | |
| [32 machines](../results/dozens/README.md) on one server | 32 of 32 went on after one crash with build 0c6fcfa0f832, a lab commit, not public under this id ([its id here](COMMITS.md)), silent for 5,648 to 7,412 ms. <!-- fact: dozens-2-went-on, dozens-2-shortest-pause-ms, dozens-2-pause-ms --> In a round before it with a full storage pool, 19 of 32 went on. <!-- fact: dozens-1-went-on --> | virtax v0.1.19 alone, 0 of 32 <!-- fact: dozens-plain-2-went-on --> |
| [Six stock images](../results/images/README.md): nginx, MySQL, memcached, Vault, Node.js, Java | 6 of 6 kept their client's connection, and those that keep something in memory still had it, in one crash each with build 0c6fcfa0f832, the same lab commit. <!-- fact: images-1-went-on --> | virtax v0.1.19 alone, 0 of 6 <!-- fact: images-plain-1-went-on --> |
| [Another Linux under a running machine](../results/change/README.md), **with a side build that is not the one I hand in:** 0eca1af5444e, a lab commit, [here one commit on a branch of its own](https://github.com/StephenSook/as-you-were/commit/1e70cd4f973304c25e3d9027a77208f792531929) | `raise patch` gave a virtual server another Linux, and its machine went on in 14 of 14 changes: 13 to the other Ubuntu kernel version, and one a fresh start of the same one. The caller heard nothing for 1,267 ms in the middle and 3,291 ms at the longest. <!-- fact: change-again-went-on, change-again-silence-ms --> The same series before it, which my own script broke off before its last control: 14 of 14. With a larger kept region: 2 of 2. <!-- fact: change-one-went-on, change-eight-went-on --> These are never added together. One computer, one small machine (two in one round), and never a real server. | A module that reads kept memory of another format was refused, and nothing changed. One that hid this lost the machine, as it has to be. <!-- not a result: two planted controls, on the page of these rounds --> |
| [Three disks](../results/three-disks/README.md) in one machine, seven writers | 3 of 3 rounds passed with build de53afe1b. Of 81,987 confirmed lines, 81,987 were on their own disk. <!-- fact: three-disks-went-on, three-disks-lines-kept --> | virtax v0.1.19 alone, one crash: both machines and all seven connections were lost. <!-- not a result: the one control round, kept beside the three --> |
| [Power cut](../results/disk-forgets-2/README.md) on drives that forget some or all unflushed writes | Of 328,119 confirmed blocks, none were lost in 60 cuts. The machine starts again from disk. <!-- fact: forgets-2-blocks-lost, forgets-2-blocks-confirmed --> | Without the flush the storage server refused the disk in 10 of 10 cuts. <!-- fact: forgets-2-no-flush-that-lack --> |
| [Disk server killed](../results/disk-server-killed/README.md) at any moment, and its links broken between the kills | In 14,500 runs with 43,519 kills and 56,421 broken links no machine read a byte that it may not see. Another 6,000 runs, with single rings stopped, found none either. The disk is a plain file here, and the test plays the machine and the monitor. <!-- fact: killed-server-runs-failed, killed-server-kills, killed-server-links, killed-server-ring-runs-failed --> | 7 of 9 planted faults made runs fail. Neighbouring tests find the other two. <!-- fact: killed-server-faults-found --> |

### GitHub's public computers

| What `./try` ran | Judged crashes | Rounds without a verdict |
| --- | --- | --- |
| [The build that I hand in, 969a6ec05115](../results/github-long/README.md). Each first caller was asked for at least 600 s after the crash <!-- not a result: what the plan of the series says --> | Machine and that connection went on after 64 of 64, and it was answered until then <!-- fact: github-long-went-on --> | 54, among them all 46 on an AMD EPYC 7763 <!-- fact: github-long-no-verdict, github-long-7763-judged --> |
| [My earlier build 9f075e0ac7ff](../results/github-ours/README.md) | Machine and open connection went on after 21 of 22 <!-- fact: ours-public-carried-on --> | 11 <!-- fact: ours-public-not-judged --> |
| [virtax v0.1.21 alone](../results/github-plain-0.1.21/README.md) | Machine started again and lost its memory and connection in 4 of 4 <!-- fact: plain-0.1.21-lost --> | 1 <!-- fact: plain-0.1.21-not-judged --> |
| [virtax v0.1.24 alone](../results/github-plain-0.1.24/README.md), the newest of 27 December 2026 | Machine started again and lost its memory and connection in 4 of 4 <!-- fact: plain-0.1.24-lost --> | 0 <!-- fact: plain-0.1.24-not-judged --> |
| [virtax v0.1.29 alone](../results/github-plain-0.1.29/README.md), the newest when I played it on 31 December 2026 | Machine started again and lost its memory and connection in 5 of 5 <!-- fact: plain-0.1.29-lost --> | 0 <!-- fact: plain-0.1.29-not-judged --> |
| [virtax v0.1.30 alone](../results/github-plain-0.1.30/README.md), the newest when I played it on 1 January 2027 | Machine started again and lost its memory and connection in 4 of 4 <!-- fact: plain-0.1.30-lost --> | 0 <!-- fact: plain-0.1.30-not-judged --> |

Two moments that no round had met before, also on GitHub's computers and with the build that I hand in. The test and not `./try` played them.

| When the server crashed | What came | Rounds without a verdict |
| --- | --- | --- |
| [While a machine started its program for the first time](../results/moments/README.md), with the drive held so that it took long | The machine went on and its program was started once, after 21 of 21 crashes <!-- fact: moments-start-once --> | 1 <!-- fact: moments-start-not-judged --> |
| [Again, while the second Linux was bringing its machine back](../results/moments/README.md) | No machine went on, as [the limits](LIMITS.md#what-to-know-first) say. After 22 of 22 it was started again from its disk, with the last question on it that it had confirmed <!-- fact: moments-back-from-its-disk, moments-back-kept-its-memory, moments-back-lost-a-write --> | 0 <!-- fact: moments-back-not-judged --> |

In the lost round of the earlier build the machine went on. Its old connection gave its last answer 19.7 s after the crash. I do not know why it stopped. <!-- fact: ours-public-lost, ours-public-lost-silent-after --> That was on an AMD EPYC 7763. Of the rounds with the build that I hand in 0 of 46 on that processor were judged, so they say nothing about it. <!-- fact: github-long-7763-judged -->

In the rounds of the earlier build that passed, the latest answer I recorded was 20.8 s after the crash. A later loss would not have shown. [How long I watched](NUMBERS.md#the-crashes-with-my-build-on-computers-of-github). <!-- fact: ours-public-last-answer-longest -->

[Tests on the 100-round build before I used it](../results/release-gates/README.md) and [the program that checks the figures](../tests/facts.py).

### Results on branches of their own

These are public and not in `results/` yet. Each page has its plan and its raw files beside it. `on-0121` is with the build `036859a4f`, the cluster with `0c6fcfa0f832`, an earlier one than the build that I hand in, the control with virtax alone, and the others with `16489dd1d84f`, a lab commit and the build before the one that I hand in. The rounds of the build that I hand in, `969a6ec05115` (public as `fb0fea232ff3`, the same tree), are in `results/`: in [`rented-11`](../results/rented-11/README.md) a real server held 10 of 10 rounds of two crashes, and in [`rented-12`](../results/rented-12/README.md) 23 of 25 crashes in five other ways. <!-- not a result: counted on its own page --> So are the rows of `16489dd1d84f` on a real server: [`rented-8`](../results/rented-8/README.md) held 8 of 8 crashes, <!-- fact: rented-8-row-held --> and [`rented-9`](../results/rented-9/README.md) was lost at its second one. In [`rented-10`](../results/rented-10/README.md) the same server died in five other ways, and 24 of 25 crashes were held. <!-- not a result: counted on its own page --> In [`rented-cluster`](../results/rented-cluster/README.md) two servers of one cluster crashed at once, and the one counted run was **NOT PASSED**: the machines of one went on, and those of the other were lost, because [the driver of its network card](LIMITS.md#a-fault-in-the-driver-ice) ended its second Linux. In [`virtax-suite`](../results/virtax-suite/README.md) virtax's own tests ran in one machine while its virtual server panicked five times, twice, and 4,703 of 4,703 passed both times. Held against a run with no panic, the first pair was **NOT THE SAME**, because one test failed in the run with no panic, and the second pair, a second try, was the same. <!-- not a result: two pairs of runs, counted on their own page -->

| What was played | What came out | What to know with it |
| --- | --- | --- |
| [One virtual server crashes for 24 hours](https://github.com/StephenSook/as-you-were/blob/340fbf28f82296d096cf3edfad43b393eb2d9d64/results/again/beacon/day/README.md), no restart in between | **LOST** at crash 1,083, after 12 h 41 min. 1,082 were held <!-- not a result: its own page and raw files are on that branch --> | After the last crash the machine did not look at its memory within 60 s. The cause is not proven. [Report 2889](https://github.com/boxd-sh/virtax/issues/2889) is a lead. virtax repaired it in [v0.1.26](https://github.com/boxd-sh/virtax/releases/tag/v0.1.26). This tree is virtax v0.1.19 and does not have that repair. <!-- not a result: its own page and raw files are on that branch --> |
| [A language model answers](https://github.com/StephenSook/as-you-were/tree/0002b7961b0e07b51152268a827c807c5779d0b3/results/sentence) while its virtual server panics | Round 1 **NOT AS EXPECTED**. Round 2 **WENT ON**, silent for 6.849 s <!-- not a result: its own page and raw files are on that branch --> | In round 1 the answer came to its end, but its silence had a second part of 2.075 s. By the plan every pause but one has to be shorter than 2 s. With virtax v0.1.19 alone the answer stopped in both rounds. <!-- not a result: its own page and raw files are on that branch --> |
| [My changes on virtax v0.1.21](https://github.com/StephenSook/as-you-were/tree/38bd164d804b261055495e23ef88cf091f51876b/results/on-0121), one virtual server | 3 of 3 passed <!-- not a result: its own page and raw files are on that branch --> | No round of virtax v0.1.21 alone was played beside them. |
| [The three servers of a cluster crash one after the other](https://github.com/StephenSook/as-you-were/blob/c09f947bfeb84ca2179f06043d5e32aa2d7140d6/results/cluster-spread/README.md), all within a minute, on virtual servers | 29 of 30 runs passed, and run 27 did **NOT PASS**. 232 of 240 machines count as gone on <!-- not a result: its own page and raw files are on that branch --> | By its own files the eight machines of run 27 went on. They do not count, because the run failed before its ninth machine was made. With virtax v0.1.19 alone 0 of 3 runs passed, and none of 24 machines went on; 22 of those 24 rounds count. <!-- not a result: its own page and raw files are on that branch --> |
| [virtax v0.1.25 alone](https://github.com/StephenSook/as-you-were/blob/355b43b9f483222e79af3ac27fbfe2ea2d7b5105/results/lab-plain-0.1.25/README.md), one crash of a virtual server | The machine was **LOST**, as it has to be <!-- not a result: its own page and raw files are on that branch --> | A control, one round. With [v0.1.26 alone](../results/lab-plain-0.1.26/README.md), in `results/`, one crash lost its machine too. The newest controls are [v0.1.29 alone](../results/github-plain-0.1.29/README.md), of 31 December, lost in 5 of 5 judged crashes on GitHub's computers <!-- fact: plain-0.1.29-lost -->, and [v0.1.30 alone](../results/github-plain-0.1.30/README.md), of 1 January 2027, lost in 4 of 4 <!-- fact: plain-0.1.30-lost -->. |

## How long the machines and connections lasted

**Virtual cluster.** When all three nodes panicked within one second, 24 of 24 machines went on with the build `59704e324c85`. With virtax alone, 0 of 24 did. The fourth server, with shared storage, stayed up. [The controls ran on another computer](TESTS.md#a-cluster-of-three). <!-- fact: three-59704e324-all-went-on, cluster-plain-old-went-on -->

**A hundred crashes in a row.** One machine went through [100 crashes of its servers](../results/hundred/README.md), and virtax moved it to the other server after each. All 100 held, with one start and the same two connections. <!-- fact: hundred-held -->
It was silent for 3.057 s at the longest. Both servers were virtual, on one computer, with an earlier build, `56b716047fa7`. <!-- fact: hundred-listens-silent-s -->

<picture>
<source media="(max-width: 640px)" srcset="pictures/hundred-strip-narrow.svg">
<img alt="Two bars for each of 100 crashes, one for the connection that asks and one for the one that only listens: how long no line came. The longest are at crash 2, with 2.937 s and 3.057 s. Both connections stayed open." src="pictures/hundred-strip.svg"> <!-- fact: hundred-held, hundred-asks-silent-s, hundred-listens-silent-s -->
</picture>

**One lost connection.** On [GitHub's virtual servers](../results/github-ours/README.md), my earlier build `9f075e0ac7ff` kept the machine and connection after 21 of 22 judged crashes. Another 11 ended without a verdict. <!-- fact: ours-public-carried-on --> <!-- fact: ours-public-not-judged -->
In the lost round the machine went on, but the connection gave its last answer 19.7 s after the crash. I don't know why. <!-- fact: ours-public-lost, ours-public-lost-silent-after -->
In the rounds that passed, the latest recorded answer came 20.8 s after the crash. I could have missed a later loss. <!-- fact: ours-public-last-answer-longest -->

An uncounted machine on the rented server [answered for ten minutes](../results/rented-2/README.md) on one connection in all three runs. <!-- not a result: old.txt in results/rented-2 -->

**A processor that hangs.** Linux's own watchdog makes a panic of it after about half a minute. In two runs on virtual servers 8 of 8 machines then went on, silent for 31.6 s at the longest. <!-- fact: ways-to-die-ours-hang-went-on, ways-to-die-ours-hang-silent-s -->

## Measured, and only built

| What was checked | On what | What that does not show |
|---|---|---|
| Memory module: finds its layers, regions and pages again | QEMU servers, no machine running on them: with the 100-round build 390 of 390 crashes, one at each step (`results/module/crash-steps-de53afe1b.txt`), and 56 of 56 cases (`results/module/crashes-de53afe1b.txt`); 1000 of 1000 at random moments with an older build (`results/module/crash-busy.txt`) | a running machine after the crash <!-- fact: module-crash-steps-release, module-crash-cases-release, module-crash-busy --> |
| Monitor: a machine goes on | the five counted crashes, 5 of 5 (`results/vx`); 200 of 200 stops made each access once (`results/stops`), and 200 of 200 again on the build before the 100-round build (`results/stops-59704e324`) | a machine that sleeps at the crash <!-- fact: vx-went-on-qemu-00354d0e-00354d0e, counted-stops --> |
| Storage: confirmed writes stay | the cluster runs, shared pool: 1,414 of 1,414 writes confirmed before the crash (`results/three-59704e324`) | lost power, a lying drive, a crash of the pool <!-- fact: three-59704e324-all-confirmed-before-on-disk --> |
| Network: objects and connections are back | virtual servers: callers without a machine 3 of 3, objects 3 of 3 (`results/net`) | real network cards; that with the 100-round build every setting is as before at once <!-- fact: counted-callers, counted-network-objects --> |
| Second Linux: starts at the crash and takes over | the five counted crashes, 5 of 5 (`results/vx`), and on a real server, loaded by the installed service, 3 of 3 (`results/rented-2`), 3 of 3 (`results/rented-3`) and 100 of 100 (`results/rented-4`), AMD processors | a processor by Intel; a server that was left alone from the installation to the crash <!-- fact: vx-went-on-qemu-00354d0e-00354d0e, rented-2-went-on-metal-59704e32-59704e32, rented-3-went-on-metal-de53afe1-de53afe1, rented-4-went-on-after-100 --> |
| Worker: what came back is not started again | seen inside whole rounds (`results/vx`), and once each with four kinds of machines on virtual servers: virtax's worker started again three times, a crash after that, and a crash of a new server (`results/worker-restarts`, not counted) | how often it goes well when the worker was started again before; that on a real server <!-- not a result: what an uncounted round did --> |
| A machine that was made larger while it ran keeps its size, its memory and its counts | three crashes of virtual servers, not counted, one of them 0.1 s after the order (`results/resized`) | how often; at which step of such a change; a machine that was made smaller <!-- not a result: three uncounted rounds --> |
| Gate: answers of a strict machine wait | one virtual server, virtax v0.1.18 (`results/hold-1`, `results/still-2`) | nothing opens it by itself; no receiver outside the server; two known ways past it when the machine resets its card (`docs/HOLD.md`, "Known gaps") |
| Cluster: its servers crash at once | three virtual servers, 24 of 24 machines (`results/three-59704e324`) | real servers; the pool server crashing <!-- fact: three-59704e324-all-went-on --> |
| Models: take-over by another server | searches inside small bounds (`models/results`) | that the code is right; that take-over is not in this tree |

**Five of the module's 56 cases failed when they were first played with the 100-round build.** They load the module after a crash and asked whether it leaves the whole crash record as it was. Since 23 December the module takes two places of that record for the next crash when it starts, and what goes on with the machines has copied the record before that. The test now names those two places word by word, and every other word that changed is still an error. I checked it with two faults planted in the module: it named the right word both times. The build itself was not changed. `results/module/crashes-de53afe1b.txt` has the rounds that failed too. <!-- fact: module-crash-cases-release -->

## What must be zero

In plain words, four of the rows below:

| What must not happen | How often it did |
|---|---|
| A confirmed block of a disk is gone after a power cut of a virtual server, whose drive forgets what was not flushed | Not once in 328,119 confirmed blocks <!-- fact: forgets-2-blocks-lost, forgets-2-blocks-confirmed --> |
| The storage server is killed while a machine writes, and the disk has wrong bytes then | 0 of 14,500 runs <!-- fact: killed-server-runs-failed --> |
| A server says that it is not protected while it only runs its machines | 0 of 211 looks <!-- fact: age-not-protected, age-looks --> |
| A machine went on after a crash, and its connection stopped answering later | **1 of 22** judged crashes on GitHub's servers, with an earlier build <!-- fact: ours-public-lost --> |

Each row names a fault to look for. Values above zero include faults on earlier builds. Several rows can describe the same crash.

For lost blocks the tries count confirmed blocks. For a download the value counts missing bytes or resets. The `points` rows give the median loss per round. The `keep-grew` rows give the difference in KiB between the largest and smallest sizes of `/keep`.

<!-- zeros begin -->
| Fact | Value | Tries | Unit of a try | Results |
|---|---:|---:|---|---|
| `age-bad` | 0 | 32 | connections | [metal/age](../results/metal/age/README.md) <!-- fact: age-bad, age-connections --> |
| `age-long-waits-elsewhere` | 0 | 20 | connections | [metal/age](../results/metal/age/README.md) <!-- fact: age-long-waits-elsewhere --> |
| `age-not-protected` | 0 | 211 | looks | [metal/age](../results/metal/age/README.md) <!-- fact: age-not-protected, age-looks --> |
| `age-keep-grew` | 0 | 211 | looks | [metal/age](../results/metal/age/README.md) <!-- fact: age-keep-grew, age-looks --> |
| `stay-keep-grew` | 0 | 36 | looks | [metal/long-stay](../results/metal/long-stay/README.md) <!-- fact: stay-keep-grew, stay-looks --> |
| `away-crash-ours-59704e324-missing` | 0 | 3 | downloads | [away-crash](../results/away-crash/README.md) <!-- fact: away-crash-ours-59704e324-missing --> |
| `away-crash-ours-59704e324-reset` | 0 | 3 | downloads | [away-crash](../results/away-crash/README.md) <!-- fact: away-crash-ours-59704e324-reset --> |
| `ours-public-lost` | 1 | 22 | judged crashes | [github-ours](../results/github-ours/README.md) <!-- fact: ours-public-lost --> |
| `one-of-three-ours-called-dead` | 0 | 3 | servers | [one-of-three](../results/one-of-three/README.md) <!-- fact: one-of-three-ours-called-dead --> |
| `three-59704e324-one-called-dead` | 0 | 3 | servers | [three-59704e324](../results/three-59704e324/README.md) <!-- fact: three-59704e324-one-called-dead --> |
| `device-address-after` | 0 | 500 | devices | [net](../results/net/README.md) <!-- fact: device-address-after --> |
| `cold-without` | 0 | 50 | starts | [cold-starts](../results/cold-starts/README.md) <!-- fact: cold-without --> |
| `place-placed-less` | 0 | 120 | starts | [place](../results/place/README.md) <!-- fact: place-placed-less --> |
| `place-placed-none` | 0 | 120 | starts | [place](../results/place/README.md) <!-- fact: place-placed-none --> |
| `restarts-unprotected` | 0 | 20 | starts | [place](../results/place/README.md) <!-- fact: restarts-unprotected --> |
| `idle-without-shadow-stacks` | 0 | 3 | servers | [idle](../results/idle/README.md) <!-- fact: idle-without-shadow-stacks --> |
| `module-struct-pages-wrong` | 0 | 7556608 | pages | [module](../results/module/struct-pages.txt#L163) <!-- fact: module-struct-pages-wrong --> |
| `power-cuts-blocks-lost` | 0 | 58182 | blocks | [disk-power](../results/disk-power/README.md) <!-- fact: power-cuts-blocks-lost, power-cuts-blocks-confirmed --> |
| `forgets-blocks-lost` | 0 | 308190 | blocks | [disk-forgets](../results/disk-forgets/README.md) <!-- fact: forgets-blocks-lost, forgets-blocks-confirmed --> |
| `forgets-2-blocks-lost` | 0 | 328119 | blocks | [disk-forgets-2](../results/disk-forgets-2/README.md) <!-- fact: forgets-2-blocks-lost, forgets-2-blocks-confirmed --> |
| `killed-server-runs-failed` | 0 | 14500 | runs | [disk-server-killed](../results/disk-server-killed/README.md) <!-- fact: killed-server-runs-failed --> |
| `killed-server-ring-runs-failed` | 0 | 6000 | runs | [disk-server-killed](../results/disk-server-killed/README.md) <!-- fact: killed-server-ring-runs-failed --> |
| `silent-monitor-repair-let-go` | 0 | 5 | turns | [silent-monitor-2](../results/silent-monitor-2/README.md) <!-- fact: silent-monitor-repair-let-go --> |
| `points-rounds-ours-answers-gone` | 0.0 | 2 | rounds | [points](../results/points/README.md) <!-- fact: points-rounds-ours-answers-gone --> |
| `points-rounds-ours-writes-gone` | 0.0 | 2 | rounds | [points](../results/points/README.md) <!-- fact: points-rounds-ours-writes-gone --> |
| `points-again-ours-answers-gone` | 0 | 1 | rounds | [points](../results/points/README.md) <!-- fact: points-again-ours-answers-gone --> |
| `points-again-ours-writes-gone` | 0 | 1 | rounds | [points](../results/points/README.md) <!-- fact: points-again-ours-writes-gone --> |
| `elsewhere-ours-00354d0e3-cut-refused` | 0 | 1 | handovers | [elsewhere](../results/elsewhere/README.md) <!-- fact: elsewhere-ours-00354d0e3-cut-refused --> |
| `elsewhere-ours-00354d0e3-cut-stayed` | 1 | 1 | handovers | [elsewhere](../results/elsewhere/README.md) <!-- fact: elsewhere-ours-00354d0e3-cut-stayed --> |
| `elsewhere-ours-00354d0e3-cut-no-start` | 1 | 1 | handovers | [elsewhere](../results/elsewhere/README.md) <!-- fact: elsewhere-ours-00354d0e3-cut-no-start --> |
| `elsewhere-ours-35828c8be-cut-refused` | 0 | 3 | handovers | [elsewhere](../results/elsewhere/README.md) <!-- fact: elsewhere-ours-35828c8be-cut-refused --> |
| `elsewhere-ours-35828c8be-cut-stayed` | 0 | 3 | handovers | [elsewhere](../results/elsewhere/README.md) <!-- fact: elsewhere-ours-35828c8be-cut-stayed --> |
| `elsewhere-ours-35828c8be-cut-no-start` | 0 | 3 | handovers | [elsewhere](../results/elsewhere/README.md) <!-- fact: elsewhere-ours-35828c8be-cut-no-start --> |
| `still-1-idle-differ` | 0 | 200 | instants | [still-1](../results/still-1/facts.txt#L7) <!-- fact: still-1-idle-differ --> |
| `still-1-idle-not-whole` | 0 | 200 | instants | [still-1](../results/still-1/facts.txt#L6) <!-- fact: still-1-idle-not-whole --> |
| `still-1-load-differ` | 0 | 15003 | instants | [still-1](../results/still-1/facts.txt#L14) <!-- fact: still-1-load-differ --> |
| `still-1-load-not-whole` | 4 | 15007 | instants | [still-1](../results/still-1/facts.txt#L13) <!-- fact: still-1-load-not-whole --> |
| `still-1-pages-not-told` | 0 | 6 | instants | [still-1](../results/still-1/facts.txt#L19) <!-- fact: still-1-pages-not-told --> |
| `still-1-pages-while-still` | 0 | 3 | instants | [still-1](../results/still-1/facts.txt#L17) <!-- fact: still-1-pages-while-still --> |
| `still-2-idle-differ` | 0 | 200 | instants | [still-2](../results/still-2/facts.txt#L7) <!-- fact: still-2-idle-differ --> |
| `still-2-idle-not-whole` | 0 | 200 | instants | [still-2](../results/still-2/facts.txt#L6) <!-- fact: still-2-idle-not-whole --> |
| `still-2-load-differ` | 0 | 12063 | instants | [still-2](../results/still-2/facts.txt#L14) <!-- fact: still-2-load-differ --> |
| `still-2-load-not-whole` | 0 | 12063 | instants | [still-2](../results/still-2/facts.txt#L13) <!-- fact: still-2-load-not-whole --> |
| `still-2-pages-not-told` | 0 | 6 | instants | [still-2](../results/still-2/facts.txt#L19) <!-- fact: still-2-pages-not-told --> |
| `still-2-pages-while-still` | 0 | 3 | instants | [still-2](../results/still-2/facts.txt#L17) <!-- fact: still-2-pages-while-still --> |
| `traps-at-once-before` | 61 | 9456 | turns | [traps-below](../results/traps-below/README.md) <!-- fact: traps-at-once-before --> |
| `traps-at-once-after` | 5 | 38544 | turns | [traps-below](../results/traps-below/README.md) <!-- fact: traps-at-once-after --> |
| `traps-loose-after-a-crash` | 5 | 88 | rounds | [traps-below](../results/traps-below/README.md) <!-- fact: traps-loose-after-a-crash --> |
<!-- zeros end -->

## Faults I planted

I also spoilt things on purpose, to see whether my own checks notice it: parts of the product, its programs, result files, and what a server tells its Linux. [PLANTED.md](PLANTED.md) has one table of them. It begins with the faults that a check missed. One of these is open in the 100-round build, `de53afe1b208`: after a hardware error that says that a processor's state is damaged, the machines go on, and they should not. With the build after it nothing goes on then ([`hardware-refusal`](../results/hardware-refusal/README.md)).

**A judge that had nothing to read must not say that all is well.** `tests/rounds/test_nothing.py` gives each program that judges or counts my rounds too little: no folder, an empty one, empty files, or a plan of which no round was played, 90 cases or more in all. When I wrote it on 26 December, one program called a disk good after a plan without a single step, and three ended without a complaint when they had been given no round. All four say it now. The plans of my published disk rounds have steps, so no result changed. <!-- not a result: what a test of my own programs does -->

## Tests I kept from virtax

Of virtax's own 5,270 Rust tests, 5,225 stand unchanged in this tree. I changed 45 and removed none: [which, and why](#which-45-they-are-and-why). In the [public CI run](https://github.com/StephenSook/as-you-were/actions/runs/51874273681) of the 100-round build the `suite` jobs ran 4,975 of the 5,270 on my build, and none failed. [The other 295](../tests/ci/ran.txt) did not run there: virtax itself marks 234 as ignored, 58 were not in that build, and I left out 3 that need a quiet computer. <!-- not a result: what tests/ci/ran.py read in the logs of that run --> In [a clone](../README.md#try-it), `python3 tests/ci/theirs.py` counts virtax's tests. <!-- not a result: what tests/ci/theirs.py prints -->

In the 100-round build, `de53afe1b208`, 5,239 were unchanged and 31 changed. Count them in a clone with `python3 tests/ci/theirs.py`, for another build with its commit behind it. <!-- not a result: what tests/ci/theirs.py prints --> [`ran.py`](../tests/ci/ran.py) made that list from the logs of the 25 `suite` jobs. <!-- not a result: how many jobs that run had --> The run [through five crashes](../results/virtax-suite/README.md) counts in another way: its 4,703 tests are 4,677 of the 5,270, some of them in two programs. <!-- not a result: what that page counts -->

**The makers' own proof of a release.** virtax's makers prove a release on a host with a script of their own. I played it on GitHub's computers with virtax v0.1.19 alone and with the virtax of the build that I hand in. On Intel each of the two passed in 6 of 7 runs. On an AMD EPYC 9V45 virtax alone passed in 3 of 4 and my build in 4 of 4, on the slower EPYC 9V74 virtax alone in 3 of 9 and **my build in 1 of 10**. <!-- fact: hosts-proof-plain-passed-intel, hosts-proof-ours-passed-intel, hosts-proof-amd-plain-passed-9v45, hosts-proof-amd-ours-passed-9v45, hosts-proof-amd-plain-passed-9v74, hosts-proof-amd-ours-passed-9v74 --> On an EPYC 7763 neither passed. The script crashes nothing and says nothing about what my build is for. [Every run, and what failed](../results/hosts-proof/README.md).

### Which 45 they are, and why

`python3 tests/ci/theirs.py` names each one, and git has each difference between [the import](VIRTAX-IMPORT.md) and this tree. The 31 of the 100-round build are among them. I sorted them by reading the differences: <!-- not a result: read in the differences, held against what tests/ci/theirs.py prints -->

| Why the test changed | In this tree | In the 100-round build | Where |
|---|---:|---:|---|
| Something that the test calls has one more argument, field or name by my changes. What it asks for is the same, and one of them also wants the new field left out | 25 | 13 | 19 in `virtax/worker/bin/src`, 3 in `virtax/sdk/rust/tests/nodes.rs`, 2 in `virtax/client`, 1 in `virtax/worker/vmm/src` |
| It asks for more than before, such as the line of a machine that did not come back, or the sizes of the module's new calls | 7 | 5 | 2 each in `virtax/cli/tests/machine.rs`, `virtax/worker/bin/src/work/tests/arrived.rs` and `virtax/worker/kernel/src/lib.rs`, 1 in `virtax/worker/network/src/tests.rs` |
| It prepares, waits or measures in another way: it reads the terminal's settings before `vx` can change them, asks the module whether a file is full and does not go by the clock, or counts the memory that is kept. One of these leaves out a size for which too little memory is kept | 12 | 12 | 7 in `virtax/worker/kernel/tests/memory`, 4 in `virtax/cli/tests/terminal.rs`, 1 in `virtax/worker/bin/src/work/tests/last.rs` |
| It says more when it fails | 1 | 1 | `virtax/worker/bin/src/work/tests/last.rs` |

<!-- not a result: the sums are those that tests/ci/theirs.py prints for this tree and for de53afe1b208 -->

## Tests that fail now and then on GitHub's runners

On 30 December 2026 these eleven tests failed in public CI runs. Each passed when the failed job was run once more, on the same commit. I changed no bound for them. "virtax's own" means that the test is word for word the one of [the import](VIRTAX-IMPORT.md) of v0.1.19, commit `34a012b4f`. <!-- not a result: read in the logs of the runs that are linked -->

| Test | Whose | What failed | First attempt of the run |
|---|---|---|---|
| `a_left_over_kept_while_others_are_swept_does_not_wait_for_their_removal`, [work/tests/giving_up.rs:164](../virtax/worker/bin/src/work/tests/giving_up.rs#L164) | virtax's own, and so is the code that it times | It took 156.7, 107.6, 161.6 and 179.6 ms, and less than 100 ms is asked. In that time are two syncs of a real disk. My tree has 6,023 Rust tests in `virtax/` and virtax has 5,270, so in mine more tests can load that disk at the same time <!-- not a result: read in four logs, and what tests/ci/theirs.py prints --> | [first](https://github.com/StephenSook/as-you-were/actions/runs/52642580880/attempts/1), [second](https://github.com/StephenSook/as-you-were/actions/runs/52706226975/attempts/1), [third](https://github.com/StephenSook/as-you-were/actions/runs/52738596924/attempts/1), [fourth](https://github.com/StephenSook/as-you-were/actions/runs/52789152236/attempts/1) |
| `the_layers_under_a_region_let_go_are_named_while_it_is_removed`, [work/tests/let_go.rs:945](../virtax/worker/bin/src/work/tests/let_go.rs#L945) | virtax's own. In the function that it calls one line is mine, and it comes after the word that is missing here | 100 ms after the order, the reason "its region is being removed" was not there yet <!-- not a result: a setting of the test --> | [run](https://github.com/StephenSook/as-you-were/actions/runs/52738596924/attempts/1) |
| `a_machine_whose_state_was_taken_comes_back_held_until_it_is_let_run`, [tests/kept/crash.rs:181](../virtax/worker/vmm/tests/kept/crash.rs#L181) | Mine | The machine's monitor had ended where the test waits for it to stand still | [run](https://github.com/StephenSook/as-you-were/actions/runs/52706226975/attempts/1) |
| `the_worker_is_told_of_a_place_given_back_once_no_kept_answer_names_it`, [src/keep_tests.rs:1067](../virtax/worker/storage/src/keep_tests.rs#L1067) | Mine | The disk was refused as missing where an answer is asked for | [run](https://github.com/StephenSook/as-you-were/actions/runs/52707533999/attempts/1) |
| `a_cluster_whose_receiver_never_answers_works_as_always`, [tests/usage_reports.rs:476](../virtax/control/bin/tests/usage_reports.rs#L476) | virtax's own, and so is the code of the reports. Other parts of that program have changes of mine | "the leader never said a report was lost". Another node had become the leader meanwhile | [run](https://github.com/StephenSook/as-you-were/actions/runs/52728634097/attempts/1) |
| `a_follower_that_stops_answering_while_the_leader_waits_is_brought_up_to_date_once_back`, [tests/answering.rs:528](../virtax/cluster/tests/answering.rs#L528) | virtax's own, and nothing in `virtax/cluster` is changed | "the leader counted how far behind the node was": it had counted nothing | [run](https://github.com/StephenSook/as-you-were/actions/runs/52688287317/attempts/1) |
| `a_monitor_is_ready_when_somebody_listens_and_not_when_its_socket_has_a_name`, [src/machines.rs:606](../raise/next/src/machines.rs#L606) | Mine | The socket without a listener was gone, or something answered there | [run](https://github.com/StephenSook/as-you-were/actions/runs/52659688718/attempts/1) |
| `only_a_monitor_that_is_surely_gone_does_not_count`, [src/monitors.rs:57](../raise/first/src/monitors.rs#L57) | Mine | With no time given it wants both monitors counted, because no answer can be there yet. Another thread asks, and here it already had the refusal of the one that was gone. So one was counted, and that is true too <!-- not a result: read in the code --> | [run](https://github.com/StephenSook/as-you-were/actions/runs/52784475156/attempts/1) |
| `test_interrupt_each_step`, [tests/qemu/test_cleanup.py:29](../tests/qemu/test_cleanup.py#L29) | Mine | The third of its four cases: "cleanup incomplete: child". It stops a program right after it was started, and the cleanup knows its own program by a word in that one's environment. As I read it, that word cannot be read for a moment while the program takes the place of the one that started it, so the cleanup left it alone and said so. That is not shown <!-- not a result: read in the code --> | [run](https://github.com/StephenSook/as-you-were/actions/runs/52798004928/attempts/1) |
| `a_place_kept_for_a_put_and_granted_again_here_keeps_what_its_new_holder_wrote`, [tests/engine.rs:9887](../virtax/worker/storage/tests/engine.rs#L9887) | virtax's own. Other parts of the storage program have changes of mine | "S granted to B, its write pushed" did not come within the 30 s that the test waits for it <!-- not a result: a setting of the test --> | [run](https://github.com/StephenSook/as-you-were/actions/runs/52849314188/attempts/1) |
| `a_read_that_fails_after_a_crash_does_not_cost_the_disk_a_write`, [engine/pool_reads.rs:177](../virtax/worker/storage/tests/engine/pool_reads.rs#L177) | Mine | Within the 60 s that it waits, the place's log did not reach the checkpoint that was due: "still to give back [], a checkpoint due true" <!-- not a result: a setting of the test --> | [run](https://github.com/StephenSook/as-you-were/actions/runs/52857425582/attempts/1) |

I read the code of the first one, and it fits a slow disk. That is not measured. `only_a_monitor_that_is_surely_gone_does_not_count` races two threads, and it stays as it is, because it stands in a file of the build that I hand in. Why the others failed is not known. The first and the fifth run alone since commit [`1a1ced66a`](https://github.com/StephenSook/as-you-were/commit/1a1ced66a) ([tests/ci/alone.txt](../tests/ci/alone.txt)), as virtax tests of their kind already do. Both tests are unchanged. The tenth runs alone since commit [`5c8111b72`](https://github.com/StephenSook/as-you-were/commit/5c8111b72) of 23 December, and it failed alone. <!-- not a result: what the list of CI says --> Two more tests of mine failed on that day and are repaired since: the start of `tests/hundred` ([run](https://github.com/StephenSook/as-you-were/actions/runs/52712654609/attempts/1)) and one of the live page ([run](https://github.com/StephenSook/as-you-were/actions/runs/52702735573/attempts/1)).

## What N of N shows

If N rounds in a row go well, the true failure rate can still be as high as `1 - 0.05^(1/N)`, with 95% confidence. That holds only for rounds that are alike and independent, so it says little about another server, load or fault. The bound of this table is one-sided. The page of the [100 crashes](../results/rented-4/README.md) gives a two-sided one, which leaves a little more room for failures with the same N. <!-- not a result: a rule of statistics -->

| What went well | Folder | Rounds | May still fail in up to |
|---|---|---|---|
| a quiet machine with one processor goes on, in my own rig | `results/crash-1` | 5 of 5 | 45% <!-- fact: counted-quiet-machine, counted-quiet-machine-bound --> |
| the same with a busy processor, crashed at one of 15 places in KVM's own work for that processor | `results/processors`, `one-1` and `one-2` | 30 of 30, two at each place | 9.5%, for one place 78% <!-- fact: counted-places, counted-places-bound --> |
| the same after a panic out of the server's timer interrupt, on the processor that runs the machine | `results/processors`, `interrupt` | 10 of 10 | 26% <!-- fact: counted-interrupt, counted-interrupt-bound --> |
| a machine with two busy processors goes on, crashed while KVM takes the timer's interrupt, each processor of the test server on one of its own | `results/traps-below/after-a-crash` | 10 of 10 | 26% <!-- fact: counted-timer-taken, counted-timer-taken-bound --> |
| every network object is there again, with a program from before the 100-round build: that one changes three settings of each card for a while | `results/net/network-1` and two more | 3 of 3 | 63% <!-- fact: counted-network-objects, counted-network-objects-bound --> |
| callers' connections go on, without a machine | `results/net/callers-1` and two more | 3 of 3 | 63% <!-- fact: counted-callers, counted-callers-bound --> |
| an access is made once although its monitor was stopped | `results/stops`, and again `results/stops-59704e324` | 200 of 200 each time, in ten cells of 20 | 1.5%, for one cell 14% <!-- fact: counted-stops, counted-stops-bound --> |
| the module finds memory again after a crash at each of its steps | `results/module/crash-steps.txt`, and with the 100-round build `crash-steps-de53afe1b.txt` | 390 of 390 each time | not said: each step was tried once with each build <!-- fact: module-crash-steps, module-crash-steps-release --> |
| the same after a crash at a random moment, with 16 threads that write, with an older build | `results/module/crash-busy.txt` | 1000 of 1000 | 0.3% <!-- fact: module-crash-busy, module-crash-busy-bound --> |
| my reading of a machine is virtax's own save, but for timers that fired in between | `results/state-4`, `results/state-1`, `results/state-2` | 330 of 330 | 0.9% <!-- fact: counted-state, counted-state-bound --> |
| virtax v0.1.19 without my parts loses the machine (control) | `results/plain-0.1.19-1` and two more | 3 of 3 | 63% <!-- fact: counted-plain-0.1.19, counted-plain-0.1.19-bound --> |

With two busy processors it was 29 of 30 at the 15 places. In the other one the machine had missed traps before the crash (`results/processors`). <!-- fact: counted-places-two -->

In these rounds of my own rig the second Linux ran on one processor of the test server. So after the comeback both processors of a machine shared that one, and the rows above do not show two that run at the same moment after a crash. <!-- not a result: a limit of those rounds -->
There are such rounds, but few. After each of the 3 crashes of a real server its second Linux had woken 11 of the 12 processors when the machine went on. The machine had two, and the judges asked each of them to run again and to have a timer fire (`results/rented-2`). It was not busy. <!-- fact: rented-2-went-on-metal-59704e32-59704e32 -->
With both busy there are the four crashes with eight machines on that server, also with 11 of 12 processors awake: <!-- not a result: how these crashes were made, results/rented-traps-1 --> 32 of 32 machines went on, <!-- fact: rented-traps-1-went-on --> and in the three crashes without a planted fault <!-- not a result: which of the four they are --> 24 of 24 missed no trap (`results/rented-traps-1`). <!-- fact: rented-traps-1-whole --> And there is one round on a virtual server where all processors but one ran: the machine went on, and missed 24 traps of a hardware breakpoint (`results/traps-below/after-a-crash`, `whole-1`). It counts as WRONG. <!-- not a result: one round, told on its own page -->

No model checks the order of writes: those in [MODELS.md](MODELS.md) are about a takeover by another server, which is not in this tree.
