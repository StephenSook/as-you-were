# The builds before the one that I hand in

The [front page](../README.md) is about the build that I hand in and the one right before it, `16489dd1d84f`. This page has all series of that one, and the crashes of the builds before it. A build is named by its commit, and a "judged" machine or round is one that my two counting programs looked at.

## The build right before the one that I hand in

`16489dd1d84f`, a lab commit, [`4f9ad36f5f32`](COMMITS.md) in this repository. The build that I hand in is this one with three changes: it ends interrupts that waited when Linux died and that the next Linux never ended, goes on when an old timer gives no tick, and starts the ports of a network card in turn. The plans were public before their runs. A series that failed or was broken off keeps its row.

| Series | What came of it | Page |
|---|---|---|
| A rented server crashes eight times, with no restart between | **HELD,** 8 of 8. It was ready for the next crash 8.6 s after a panic at the latest. <!-- fact: rented-8-row-held, rented-8-row-protected --> | [The series](../results/rented-8/README.md), with its plan |
| It dies in five other ways, such as an oops or a hang | **HELD** in 24 of 25, not in one: my own test stopped it too early, so what came of it is not known <!-- not a result: counted on its own page --> | [The rounds, with their plan](../results/rented-10/README.md) |
| It was to crash 100 times under load, with no restart between | **LOST** at the second crash: the next second Linux stopped in its own start <!-- not a result: counted on its own page --> | [The row](../results/rented-9/README.md) and [one cause that I showed](../results/left-interrupt/README.md) |
| Two servers of one cluster crash at the same moment | **DID NOT PASS.** One server lost its machines: [the driver of its network card](LIMITS.md#a-fault-in-the-driver-ice) ended the second Linux <!-- not a result: counted on its own page --> | [The run](../results/rented-cluster/README.md), [the plan](https://github.com/StephenSook/as-you-were/blob/5f855d6d95b8bab6c8a38e3296a3506e67f0c66c/results/rented-cluster/plan.txt), [what changed in it](https://github.com/StephenSook/as-you-were/tree/d8e87b217a241d17a1bc5e8063c9ed5b1209923f/results/rented-cluster) |
| A virtual server was to crash for 24 hours, with no restart between | **LOST** after 12 h 41 min, at crash 1,083. The machine did not look at its memory within 60 s. [2889](https://github.com/boxd-sh/virtax/issues/2889) is a measured lead to the cause, and no proof. virtax repaired it in [v0.1.26](https://github.com/boxd-sh/virtax/releases/tag/v0.1.26). This tree is virtax v0.1.19 and does not have that repair <!-- not a result: counted on its own page --> | [The row](https://github.com/StephenSook/as-you-were/blob/340fbf28f82296d096cf3edfad43b393eb2d9d64/results/again/beacon/day/README.md), [the plan](https://github.com/StephenSook/as-you-were/blob/b84f51e328ef16fe2ecf747c42bcbcd0ff7323c7/results/again/beacon/day-plan-3.txt) |
| virtax's own tests run in a machine while its virtual server crashes five times, played twice | All 4,703 passed through the crashes, both times. Held against a run with no crash, the first pair **DID NOT PASS,** by its plan: one test [failed in the run with no crash](../results/virtax-suite/README.md#the-test-that-failed-with-no-panic), so the two are not the same. The second pair, a second try with a plan of its own, was the same <!-- not a result: counted on its own page --> | [The runs](../results/virtax-suite/README.md) |
| A language model's server crashes in the middle of its sentence | **DID NOT PASS** in round 1: the silence came in two parts. **HELD** in round 2, by a new plan, silent for 6.849 s <!-- not a result: two rounds, on their own pages --> | [Round 1](https://github.com/StephenSook/as-you-were/blob/0002b7961b0e07b51152268a827c807c5779d0b3/results/sentence/README.md), [round 2](https://github.com/StephenSook/as-you-were/blob/0002b7961b0e07b51152268a827c807c5779d0b3/results/sentence/ROUND-2.md) |

## Which build

**Which build.** The 100 crashes of the rented server and the Kubernetes test: the 100-round build, `de53afe1b208`. The moving picture, the comparison with virtax alone and the Postgres test on that server: `59704e324c85`, a build from before it. The 100 crashes in a row: `56b716047fa7`, also from before it. [All the others](NUMBERS.md#which-build-each-one-is-from). <!-- fact: rented-4-went-on-after-100, hundred-held -->

## A hundred crashes of the rented server

**100 of 100 on the rented server.** With the 100-round build its Linux then panicked [100 more times](../results/rented-4/README.md), under four loads: idle, network traffic, disk writes, and six more machines. I ordered each panic, on a freshly restarted server with new, small machines. In each round two counting programs of mine followed one machine. It went on every time, as both say, and all 75,860 writes that it had confirmed when the panic showed on the server's console were still on its disk. <!-- fact: rented-4-went-on-after-100, rented-4-confirmed-before-on-disk-metal-de53afe1-de53afe1 --> My [third count](../results/rented-4/README.md#a-third-count-and-seven-rounds-that-it-does-not-decide) of the same rounds says so of 93 and leaves 7 undecided: there the last answer from before the crash came late, so it cannot compare the machine's clock with the caller's. <!-- not a result: second-count.txt, a count beside those two programs -->
The caller heard nothing for 1,842 to 3,535 ms. The main crash results come from plans that were public before their runs: [this one](../results/rented-4/before.md) [at 21:06 UTC](../results/rented-4/README.md#what-was-done) on 26 December 2026, and the first of these crashes came at 21:27. <!-- fact: rented-4-silent-after-100 -->

Check the first of these crashes in four clicks: [the panic](https://github.com/StephenSook/as-you-were/blob/f3acbd55de671508f9f10b955ab347f07441e259/results/rented-4/h-001/console.txt#L4), [the machine's last answer before the silence](https://github.com/StephenSook/as-you-were/blob/f3acbd55de671508f9f10b955ab347f07441e259/results/rented-4/open/h-001/guest.jsonl#L318), [its next one 1,900 ms later, with the same `boot`](https://github.com/StephenSook/as-you-were/blob/f3acbd55de671508f9f10b955ab347f07441e259/results/rented-4/open/h-001/guest.jsonl#L319) and [the verdict](https://github.com/StephenSook/as-you-were/blob/f3acbd55de671508f9f10b955ab347f07441e259/results/rented-4/again.txt#L4). <!-- fact: rented-4-silence-h-001 -->

<picture>
<source media="(max-width: 640px)" srcset="pictures/hundred-real-narrow.svg">
<img alt="One bar for each of the 100 crashes of the rented server, in four groups of 25 by load: idle, network traffic, disk writes, six more machines. A bar shows how long the caller heard nothing: 1,842 to 3,535 ms, half of them 2,121.5 ms or less. The machine went on after each crash." src="pictures/hundred-real.svg"> <!-- fact: rented-4-went-on-after-100, rented-4-silent-after-100, rented-4-silent-half-after-100, rented-4-idle-after-100, rented-4-net-after-100, rented-4-disk-after-100, rented-4-eight-after-100 -->
</picture>

## On a real server

| After the panic | [virtax v0.1.19 alone](../results/rented-controls-2/README.md) | [As You Were, build 59704e324c85](../results/rented-2/README.md) |
| --- | --- | --- |
| Machine went on | 0 of 3 crashes. It restarted from disk | 3 of 3 crashes <!-- fact: rented-controls-2-went-on-metal-plain-59704e32, rented-2-went-on-metal-59704e32-59704e32 --> |
| The open connection | Reset | Kept, and silent for [1,931, 2,029 and 2,019 ms](NUMBERS.md#what-is-in-the-two-seconds-of-silence) <!-- fact: rented-2-silence-b-1, rented-2-silence-b-2, rented-2-silence-b-3 --> |
| A new connection: from the order to crash to its first answer | 65,061 to 68,384 ms <!-- not a result: new_connection_ms of the three controls, held to their files by tests/rounds/test_readme.py --> | 2,533 to 2,535 ms <!-- fact: rented-2-new-b-3, rented-2-new-b-2 --> |
| Confirmed writes of the last seconds, found on disk | 0 of 1,044. [Older ones survived](../results/rented-controls-2/README.md) in a longer test: by [design](https://docs.virtax.dev/internals/storage#writes-and-flushes) a virtax flush can return before the write reaches the drive | 920 of 920. With `/keep`, As You Were waits for the drive ([what that costs](NUMBERS.md#on-a-day-without-a-crash)) <!-- fact: rented-controls-2-confirmed-before-on-disk-metal-plain-59704e32, rented-2-confirmed-before-on-disk-metal-59704e32-59704e32 --> |

The picture shows an [earlier build](#which-build). Raw files: [virtax alone](../results/rented-controls-2/README.md) | [As You Were](../results/rented-2/README.md) It is the one at the top of [the front page](../README.md).

The controls ran beside this build, and none beside the 100-round build. [Three more](../results/rented-9/README.md#the-control-that-has-to-fail) ran beside `16489dd1d84f`, and both machines were lost each time.

With virtax v0.1.24 alone a machine was lost as well, in [4 of 4 judged rounds](../results/github-plain-0.1.24/README.md) on virtual servers, <!-- fact: plain-0.1.24-lost --> and with v0.1.25 in [one crash](https://github.com/StephenSook/as-you-were/blob/355b43b9f483222e79af3ac27fbfe2ea2d7b5105/results/lab-plain-0.1.25/README.md). With v0.1.26 alone it was lost in [one crash](../results/lab-plain-0.1.26/README.md) too. <!-- not a result: one round each of a control, on their own pages --> With v0.1.29 alone, the newest on 31 December 2026, it was lost in [5 of 5 judged crashes](../results/github-plain-0.1.29/README.md) on GitHub's computers. <!-- fact: plain-0.1.29-lost -->

In ten rounds of the 100-round build another machine had a connection from before the crash. [10 of 10](../results/rented-4/README.md#the-old-connections) still answered ten minutes later. <!-- fact: rented-4-old-went-on -->

<details>
<summary>Both crashes as a still picture, the right one to its last answer</summary>

<!-- made by tests/pictures/draw.py -->

<picture>
<source media="(max-width: 640px)" srcset="pictures/contrast-narrow.svg">
<img alt="The answers of one machine to a caller on another server. With virtax alone they stop at 672 when the server's Linux panics, and the connection is reset. With As You Were they stop at 636 for 1,931 ms, go on with 637 and rise to 1,494." src="pictures/contrast.svg"> <!-- fact: rented-2-silence-b-1 -->
</picture>

<!-- end of what draw.py made -->

</details>

In [one Postgres test on that server](../results/rented-commit-1/README.md), my program sent `COMMIT` one second after the order to crash. The same process answered 1.781 s later in the same transaction. <!-- fact: rented-commit-1-waited-s, rented-commit-1-sent-after-order-s, rented-commit-1-went-on -->

<details>
<summary>Two psql sessions on virtual servers, with and without my changes</summary>

<!-- made by tests/pictures/draw.py -->

<picture>
<source media="(max-width: 640px)" srcset="pictures/commit-narrow.svg">
<img alt="Two sessions of psql in which the same is typed while the Linux of the machine's server panics. With virtax v0.1.19 alone COMMIT gets no answer: the connection is lost 7.49 s after the panic, and psql says that it is not connected to a database. With As You Were COMMIT is answered 1.14 s after the panic, and the row is there, with the same transaction, 732, and the same process, 55." src="pictures/commit.svg"> <!-- not a result: two sessions, read from their recordings -->
</picture>

<!-- end of what draw.py made -->

Recordings: [virtax alone](../results/psql-pair/plain/psql.cast), [As You Were](../results/psql-pair/ours/psql.cast).

</details>

These crashes and the Postgres test ran on a build that misses [a processor that stops too late](../results/late-stop/README.md). Later builds check for it.

## On virtual servers

**Another test, on virtual servers: 100 crashes in a row.** One machine went through [100 crashes](../results/hundred/README.md) of two virtual servers, and virtax moved it to the other server after each. With an earlier build it kept one start and the same two connections. On one of them the caller only listened. <!-- fact: hundred-held -->

On [GitHub's virtual servers](../results/github-ours/README.md), my earlier build `9f075e0ac7ff` kept the machine and connection after 21 of 22 judged crashes. Another 11 ended without a verdict. <!-- fact: ours-public-carried-on --> <!-- fact: ours-public-not-judged -->
In the lost round the machine went on, but [the connection stopped answering](TESTS.md#how-long-the-machines-and-connections-lasted) 19.7 s after the crash. I don't know why. I could have missed a later loss. <!-- fact: ours-public-lost, ours-public-lost-silent-after -->

<details>
<summary>How long callers waited on the connections I recorded</summary>

<!-- made by tests/pictures/draw.py -->

<picture>
<source media="(max-width: 640px)" srcset="pictures/silences-narrow.svg">
<img alt="How long nothing came over each open connection when its server's Linux panicked. With virtax alone 35 lines, 31 of 6,667 to 14,816 ms and 4 of 65,461 to 68,867 ms, each lost. With As You Were 83 lines of 1,253 to 5,554 ms, and each went on." src="pictures/silences.svg"> <!-- not a result: counted from the raw files -->
</picture>

<!-- end of what draw.py made -->

[Which rounds the picture includes](pictures/README.md#silences)

</details>

<details>
<summary>One virtual server, earlier builds</summary>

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

With my build 35828c8be2ca the open sessions of psql, redis-cli and curl went on after 3 of 3 crashes, and with virtax alone after 0 of 3. <!-- fact: stock-went-on-plain, stock-went-on-ours -->

<!-- end of what arms.py made -->

[Six other stock images](../results/images/README.md) went through one crash each with a later build: nginx, MySQL, memcached, Vault, Node.js and Java. 6 of 6 kept their client's connection, and those that keep something in memory still had it. With virtax alone 0 of 6 did. Node.js and Java ran a few lines of mine. <!-- fact: images-1-went-on, images-plain-1-went-on -->

[How the two tests differ](NUMBERS.md#what-the-table-of-virtual-servers-leaves-out)

</details>
