# What the rounds showed

[Count the rented server's crashes again](../tests/second-count/README.md) or look up [which build ran each test](NUMBERS.md#which-build-each-one-is-from). [CLAIMS.md](../CLAIMS.md) links each main claim to its code, test and result. The [results index](../results/README.md) lists the raw files.

## The rented server

We published the [plan](../results/rented-2/before.md) before the first crash. We used the same three seeds for the release and for virtax alone. The judges followed one machine. They looked for the same memory, open connections and writes confirmed before the panic.

| What ran | Machine went on | What changed |
| --- | --- | --- |
| [As You Were, release 59704e324c85](../results/rented-2/README.md) | 3 of 3 <!-- fact: rented-2-went-on-metal-59704e32-59704e32 --> | The caller kept its connection. |
| [virtax v0.1.19 alone](../results/rented-controls-2/README.md) | 0 of 3 <!-- fact: rented-controls-2-went-on-metal-plain-59704e32 --> | The machine started again from disk. The caller needed a new connection. |
| [Our build with a part missing](../results/rented-controls-2/README.md) | 0 of 2 <!-- fact: rented-controls-2-went-on-metal-59704e32-59704e32 --> | We left out the kept disk once and the record of the processors once. `raise status` warned us before both crashes. |
| [Earlier build 35828c8be2ca](../results/rented-1/README.md) | 3 of 3 <!-- fact: rented-1-went-on-metal-35828c8b-35828c8b --> | One machine on the server. |

Our script stopped the [first control](../results/rented-controls-2/README.md) before the order to crash. We ran it again with the same seed. The log shows both starts.

The [front page](../README.md#on-a-real-server) counts writes confirmed before the kernel reported the panic. The [independent count](../tests/second-count/README.md) compares the final file length with the blocks expected for the whole round. The counts agree on which machines went on.

On a machine beside the one we judged, an old connection [kept answering for ten minutes](../results/rented-2/README.md) after the crash in all three runs. We did not count that machine. <!-- not a result: old.txt of the three rounds in results/rented-2 -->

### What we timed

After the order to stop the processors, 785 to 813 ms passed before the second Linux ran its first program. The drives, network and machine came back in another 1,037 to 1,062 ms. [Where the time went in each run](NUMBERS.md#what-is-in-the-two-seconds-of-silence). <!-- fact: rented-2-within-linux, rented-2-within-back -->

We timed a CPUID exit and return [without a crash](../results/rented-cost-1/README.md). The median in our first measurement was 1.54 microseconds, compared with 1.45 microseconds for virtax alone. <!-- fact: rented-cost-1-exit-before-us, rented-cost-1-exit-makers-us -->

### Eight machines at once

We crashed the server four times while the machines counted hardware breakpoints. [32 of 32 machines went on](../results/rented-traps-1/README.md). In the runs without a planted fault, 24 of 24 missed no breakpoint. <!-- fact: rented-traps-1-went-on, rented-traps-1-whole -->

In the last run we left out four writes in one machine on purpose. The test found those four and nothing else.

## Virtual servers

### A cluster of three

A fourth server held the shared storage and stayed up. The [release runs](../results/three-59704e324/README.md) used a different computer from the earlier runs and their controls. Each of our builds had three runs of each kind. The table counts machines on the servers that panicked.

| What crashed | Release 59704e324c85 | Earlier build 00354d0e3820 | virtax v0.1.19 alone |
| --- | --- | --- | --- |
| [All three within one second](CLUSTER-TEST.md#with-our-build-what-the-crash-does) | 24 of 24 | 24 of 24 | 0 of 24 <!-- fact: three-59704e324-all-went-on, cluster-ours-went-on, cluster-plain-old-went-on --> |
| [One of the three](CLUSTER-TEST.md#when-one-server-crashes-and-the-others-stay-up) | 12 of 12 | 12 of 12 | 0 of 4 in one run <!-- fact: three-59704e324-one-went-on, one-of-three-ours-went-on, one-of-three-plain-went-on --> |

When one server crashed with the release, the other worker's machines answered 2,098 of 2,098 questions. The slowest answer took 128 ms. <!-- fact: three-59704e324-one-beside-answered, three-59704e324-one-beside-slowest-ms -->

When all three crashed, the caller waited longer with the release. The silence was 2.7 to 5.6 s, with 3.3 in the middle. Earlier it was 1.4 to 2.3 s, with 1.6 in the middle. <!-- fact: three-59704e324-all-silent-s, cluster-ours-silent-s -->

The computer may explain the difference. On the same computer the older build waited as long in [two uncounted runs of each build](CLUSTER-TEST.md).

### Other tests

| Test | With As You Were | Control |
| --- | --- | --- |
| [Open sessions](../results/stock/) of `psql`, `redis-cli` and `curl` | All three went on after 3 of 3 crashes with build 35828c8be2ca <!-- fact: stock-went-on-ours --> | virtax v0.1.19 alone, 0 of 3 <!-- fact: stock-went-on-plain --> |
| [A processor hangs](../results/ways-to-die/) | Linux's watchdog turned the hang into a panic after about half a minute. In two runs with build 00354d0e3820, 8 of 8 machines went on. The longest silence was 31.6 s. <!-- fact: ways-to-die-ours-hang-went-on, ways-to-die-ours-hang-silent-s --> | |
| [Power cut](../results/disk-forgets-2/README.md) on drives that forget some or all unflushed writes | Of 328,119 confirmed blocks, none were lost in 60 cuts. The machine starts again from disk. <!-- fact: forgets-2-blocks-lost, forgets-2-blocks-confirmed --> | Without the flush the storage server refused the disk in 10 of 10 cuts. <!-- fact: forgets-2-no-flush-that-lack --> |

### GitHub's public computers

| What `./try` ran | Judged crashes | Rounds without a verdict |
| --- | --- | --- |
| [Our earlier build 9f075e0ac7ff](../results/github-ours/README.md) | Machine and open connection went on after 21 of 22 <!-- fact: ours-public-carried-on --> | 11 <!-- fact: ours-public-not-judged --> |
| [virtax v0.1.21 alone](../results/github-plain-0.1.21/README.md) | Machine started again and lost its memory and connection in 4 of 4 <!-- fact: plain-0.1.21-lost --> | 1 <!-- fact: plain-0.1.21-not-judged --> |

In the lost round our machine went on. Its old connection gave its last answer 19.7 s after the crash. We do not know why it stopped. <!-- fact: ours-public-lost, ours-public-lost-silent-after -->

In the rounds that passed, the latest answer we recorded was 20.8 s after the crash. A later loss would not have shown. [How long we watched](NUMBERS.md#the-crashes-with-our-build-on-computers-of-github). <!-- fact: ours-public-last-answer-longest -->

[Tests on the release before we used it](../results/release-gates/README.md) and [the program that checks the figures](../tests/facts.py).
