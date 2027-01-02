# What is in each folder

Most folders here are one series of rounds with its raw files, and each folder stands once in the tables below. The build that I hand in comes first, then the 100-round build, then the build before that one, then the others by what they show. A build of mine is named by its commit (a lab commit is not public under that id: [this list](../docs/COMMITS.md) has the one that it has here), and "virtax alone" is virtax as its makers publish it, with nothing of mine.

| Word | What it says |
| --- | --- |
| counted | Rounds of which a text may give a number. The folder keeps the ones that failed too. |
| control | Something is missing or broken on purpose, or it is virtax alone. It shows that the test can fail. |
| measured | A time or a cost. Nothing passes or fails. |
| not counted | A trial, a single look or a fault made on purpose. It says that something can happen, and not how often. |

Which of these ran on a real server and which on virtual ones stands in [`WHERE.md`](WHERE.md). Where to begin, with the build that I hand in:

- [`rented-13`](rented-13/) has 100 crashes of a real server, two in each of 50 rounds, and [`rented-11`](rented-11/) ten such rounds on another one.
- [`rented-12`](rented-12/) has 25 crashes in five other ways, with the two that are not held.
- [`rented-15`](rented-15/) is the installation from the public pages as they are written, and five rounds after it.
- [`live-1`](live-1/) is the plan of the crashes that come from 1 January 2027, 12:00 UTC, on [the live page](https://stephensook.github.io/as-you-were/live/).

Of the older builds, [`rented-4`](rented-4/) is a real server with the 100-round build, 100 crashes of it, [`rented-2`](rented-2/) the same server beside virtax alone, with the build before that one, and [`three-59704e324`](three-59704e324/) the three servers. [`tests/rounds/README.md`](../tests/rounds/README.md) says how to ask the judges about a folder again. [`docs/NUMBERS.md`](../docs/NUMBERS.md) goes the other way, from each number on the front page to its folder.

## The build that I hand in, 969a6ec05115

That is its lab commit. Here it is [`fb0fea232ff3`](../docs/COMMITS.md), with the same files.

| Folder | What it shows | Counts |
| --- | --- | --- |
| [`rented-11`](rented-11/) | Ten rounds of two crashes of the second rented server with this build, in the setup in which the build before it had lost the machines at the second crash of a row ([`rented-9`](rented-9/)), no counted series: **10 of 10 held.** The stuck interrupt of [`rented-9-trials`](rented-9-trials/) came up once, and the build ended it. The connection that asks can be silent for longer than before, up to 4.0 s | not counted |
| [`rented-12`](rented-12/) | The same five ways and 25 crashes as `rented-10`, on the same server, with this build. **23 of 25 held.** The two others are hangs: both machines went on, and one of three counters could not tell, so by the plan they do not count. In them one connection was silent for up to 62 s | counted |
| [`rented-13`](rented-13/) | A third rented server, of a close kind, got the build from the public pages alone: installed, with two gaps on the pages. Then 50 rounds of two crashes: **50 of 50 held.** After a first crash its connections were silent for 8 to 15 s, because the second Linux waits for a USB controller. A Postgres that is kept went on through three more crashes with its open transaction, and one beside it that is not kept started anew. The price has no number here, because its measurement broke off | counted |
| [`rented-15`](rented-15/) | The corrected install pages, followed from the first line to the last on the third rented server with its system installed anew: **as written, in 12 minutes and 3 seconds, with nothing missing.** Only root gets into what my build keeps there; what virtax v0.1.19 keeps on the server's own disk every user of it can read. Then five rounds of two crashes: **5 of 5 held** | counted |
| [`live-1`](live-1/) | The plan of the live page: 33 crashes of a rented server, one every two hours from 1 to 4 January 2027. None of them is here yet. In `trial/` is one crash of the same server from 30 December, before the plan began and not one of the 33: it held. [The live page](https://stephensook.github.io/as-you-were/live/) shows each crash of the plan when it comes | not counted |
| [`rented-14`](rented-14/) | What this build costs, beside virtax alone, on the third rented server: **a synced write takes 1.521 times as long, one time out of the machine and in again 1.060 times,** and in four other things no difference is seen. With `pgbench` and 8 clients virtax alone does 1.702 times the transactions, with one client nothing is seen | measured |
| [`film-take`](film-take/) | One shot for the film on the second rented server, no counted series: a transaction is open in `psql`, the server under that Postgres crashes, and the transaction is committed over the same connection. Two crashes, and the machine went on in both. One start before them crashed nothing, and the check did not see it | not counted |

## The 100-round build, de53afe1b208

Pages in the folders that were written before it had this name call it "the release".

| Folder | What it shows | Counts |
| --- | --- | --- |
| [`rented-3`](rented-3/) | The Linux of the rented real server panics: the machine went on in 3 of 3 crashes. `longest-wait.txt` says how long two callers waited, and `first-3` is one more round that is not counted | counted |
| [`rented-4`](rented-4/) | The same rented server, 100 real panics of its Linux under four loads: the machine went on in 100 of 100, with its connections and every confirmed write. Four more crashes for the film are beside them and not counted | counted |
| [`rented-traps-2`](rented-traps-2/) | The same server with eight machines, one crash: 8 of 8 went on and missed no trap | counted |
| [`three-disks`](three-disks/) | A machine with three disks and seven writers through three crashes, one in each round: 3 of 3 passed, and each confirmed line was on its own disk | counted |
| [`k3s`](k3s/) | A server crashes under a small Kubernetes in two of its machines. The open sessions of its users went on in 3 of 3 rounds, and Kubernetes saw no change of a node or a pod in 3 of 3. With virtax v0.1.19 alone 0 of 3 and 0 of 3 | counted |
| [`resized`](resized/) | A machine is made larger while it runs, and its server crashes some seconds later (two rounds) or 0.1 s after the order (one): it went on with its new size | not counted |
| [`first-crash`](first-crash/) | Whether the first crash of a virtual server takes longer: it did in 3 of 3 series, two of them counted ones of other folders. Why is not known. The four crashes in this folder are | not counted |
| [`unlike-halves`](unlike-halves/) | Four crashes of a virtual server whose processor has two halves with unlike caches. After a crash on the other half than the one where the second Linux was loaded no machine went on, with the build 59704e324 and with 56b716047 (one crash each); with the repair the machine went on (one crash). After one on the same half both machines went on | not counted |
| [`again`](again/) | One virtual server with one machine crashes ten times in a row and is not restarted in between, with 7a78a00db, a build after the 100-round build: the machine went on with the same two connections in 10 of 10 crashes, and the server was protected again after each | counted |
| [`machine-check`](machine-check/) | The processor of a virtual server reports an error that ends Linux, two rounds: the machines went on both times, and they should not, because their state can be damaged then | not counted |
| [`planted-faults`](planted-faults/) | The Linux of a virtual server dies of a planted fault and not of an order: seven ways, each two times with the 100-round build and two times with virtax v0.1.19 alone. With the 100-round build the machines went on after a wrong write in the kernel, after memory that was used up and after a full stack, and not after a triple fault. They also went on after an error of the processor, and they should not | not counted |
| [`hardware-refusal`](hardware-refusal/) | The same error, and other ends, with a build after the 100-round build that looks at what ended Linux: nothing went on after an error of the hardware (four rounds, and once on a server that keeps only connections), and the machines went on after the other ends (six rounds). One round with the 100-round build beside them, and two rounds without a verdict | not counted |
| [`monitor-killed`](monitor-killed/) | Only the monitor of a running machine is killed while the server's Linux runs: the machine ended and stayed stopped, as with virtax alone, and `vx machine start` started it from its disk | not counted |
| [`commit`](commit/) | The answer to COMMIT of a Postgres crashes the server. In 20 of 20 rounds the same connection had its row afterwards, and in 20 of 20 the row was there when the server started from its drive alone. With virtax v0.1.19 alone 0 of 5 and 0 of 5 | counted |
| [`broken-pages`](broken-pages/) | The hardware calls a page of a machine broken, six ways, with a build after the 100-round build that keeps a list of such pages and with virtax v0.1.19 alone. When Linux got over the error, only the machine that had read its page was ended, and no new machine got the page, also not after a crash. When Linux did not get over it, everything of that server started again: so it was when Linux itself read the page, and with virtax alone on a processor that cannot recover. One run broke off by a fault of the test | not counted |
| [`installer-halves`](installer-halves/) | What a crash leaves between the two halves of two steps of the installer, written by the test: before the two repairs the installer took it for done, and after its removal the dump tool stayed off. With the repairs every check passed | not counted |
| [`release-gates`](release-gates/) | What was played on the 100-round build before it was used | not counted |
| [`release-gates-0c6fcfa0f8`](release-gates-0c6fcfa0f8/) | The same for the release of 0c6fcfa0f832, made after this one: all seven passed | not counted |
| [`release-gates-daaf1fff1e`](release-gates-daaf1fff1e/) | The same for the release of daaf1fff1e64, made later: all seven passed, the two builds at the second try | not counted |

Its `virtax/` is that of the build in the next table byte for byte, and its `raise/` has further checks.

## The build before it, 59704e324c85

| Folder | What it shows | Counts |
| --- | --- | --- |
| [`rented-2`](rented-2/) | The Linux of a rented real server panics: the machine went on in 3 of 3 crashes. The picture at the top of the front page is made from this folder and the next, and in this one `two-seconds.txt` says where the time of the silence went and `longest-wait.txt` how long two callers waited | counted |
| [`rented-controls-2`](rented-controls-2/) | The same server with virtax v0.1.19 alone (went on in 0 of 3) and with a part of mine left out (0 of 2) | control |
| [`rented-traps-1`](rented-traps-1/) | The same server with eight machines, four crashes: 32 of 32 went on. The fourth is the control: four writes were left out on purpose, and the answer named them | counted |
| [`rented-commit-1`](rented-commit-1/) | One COMMIT of Postgres on that server, one crash, recorded | not counted |
| [`rented-cost-1`](rented-cost-1/) | What it costs on that server on a day without a crash, beside virtax v0.1.19 alone | measured |
| [`three-59704e324`](three-59704e324/) | Three virtual servers, three runs of each kind. All three crash: 24 of 24 machines went on. One crashes: 12 of 12 | counted |
| [`away`](away/) | After a comeback the machine is moved to another server and home again: 3 of 3, and 3 of 3 with virtax v0.1.19 alone, where nothing crashed | counted |
| [`move-crash`](move-crash/) | Servers crash in the middle of a live move, seven rounds: never two copies and no confirmed line missing on the disk. In three the machine went on by itself, in three a person had to start it again from its disk, one round has no result | not counted |
| [`away-crash`](away-crash/) | A machine is moved away in the middle of a download, and the server that it left crashes: each byte came in 3 of 3, and in 0 of 3 with virtax v0.1.19 alone. Only the outside sends | counted |
| [`psql-pair`](psql-pair/) | The two recorded sessions of `psql` in [EARLIER-BUILDS.md](../docs/EARLIER-BUILDS.md#on-a-real-server), one with virtax v0.1.19 alone | not counted |
| [`release-gates-59704e324`](release-gates-59704e324/) | The same for this build | not counted |
| [`tests-by-hand`](tests-by-hand/) | Four tests that no job can run, run by hand | not counted |
| [`left`](left/) | What the callers of a machine hear that cannot come back. The first of the two rounds is WRONG and stays | not counted |
| [`stops-59704e324`](stops-59704e324/) | An access to a device is made once, although its monitor was stopped in the middle: 200 of 200. No server crashed in it | counted |
| [`disk-kept-59704e324`](disk-kept-59704e324/) | The server of a disk crashes, 28 rounds of seven kinds: nothing went wrong. Its controls are in it | counted |
| [`full-disk-59704e324`](full-disk-59704e324/) | The kept disk is full when a machine starts: the machine runs, and the lack of room is named. 3 of 3 runs of one test, without a crash | counted |
| [`full-region-59704e324`](full-region-59704e324/) | A program needs one more page when the kept memory is full: it is ended, and what was written there before stays. 4 of 4 runs of one test, without a crash | counted |
| [`late-stop`](late-stop/) | A fault of this build, made to happen on purpose: a machine goes on with a state from two moments. In `installed` are seven crashes with installed builds, six of them with a late stop: this build took the machine for whole (one crash), and two later ones, 1ffdd662f and 56b716047, refused it (two and three crashes). The seventh does not count | not counted |
| [`two-builds`](two-builds/) | Why callers of the cluster waited longer than with the build before: it seems to be the computer | not counted |

## One virtual server crashes

| Folder | What it shows | My build | Counts |
| --- | --- | --- | --- |
| [`hundred`](hundred/) | One machine on two virtual servers through 100 crashes in a row, moved to the other server after each: 100 of 100 held, with one start and two open connections | 56b716047 | counted |
| [`vx`](vx/) | The five crashes in the table of [EARLIER-BUILDS.md](../docs/EARLIER-BUILDS.md#on-virtual-servers): 5 of 5 went on. `orders.txt` lists the trials before them | 00354d0e3820 | counted |
| [`stock`](stock/) | Open sessions of `psql`, `redis-cli` and `curl` through a crash: 3 of 3, and 0 of 3 with virtax v0.1.19 alone | 35828c8be2ca | counted |
| [`restarted`](restarted/) | An ordinary restart, and then a crash: 3 of 3. Two other builds beside it for comparison | 35828c8be2ca | counted |
| [`hibernate-restart-wake`](hibernate-restart-wake/) | Out of the second Linux without losing the machine, with virtax's own commands: hibernate, restart the server, wake. The machine kept its memory and the next crash was held in 4 of 5 rounds. In the first one my own program stopped before that crash. Old connections are not kept for certain | 969a6ec05115 (public as fb0fea232ff3, the same tree), 16489dd1d84f, lab commits | not counted |
| [`new-worker`](new-worker/) | A crash right after virtax's worker was started again | 35828c8be2ca | not counted |
| [`dead-timer`](dead-timer/) | A second Linux on a server whose old timer (IRQ 0) gives no tick, planted: the build before loses the machine, and one with `no_timer_check` on the second Linux's line keeps it, 6 of 6 | 16489dd1d84f, b7be05f6d0e3, lab commits | not counted |
| [`last-words`](last-words/) | The end of the dead Linux's log, read by one command while the machine runs on: the whole call trace of the panic | 16489dd1d84f, a lab commit | not counted |
| [`left-interrupt`](left-interrupt/) | An interrupt that the dead Linux left waiting and the next one never ended, seen on a real server and planted on virtual ones: the build before the repair loses the machine 5 of 5 times, the one with it keeps it through 15 of 15 crashes | 969a6ec05115, b52297dfcc85, b7be05f6d0e3, 16489dd1d84f and others, lab commits | not counted |
| [`worker-restarts`](worker-restarts/) | The worker started again three times, and two crashes with four kinds of machines | b4b3af32e | not counted |
| [`worker-or-monitor-dead`](worker-or-monitor-dead/) | virtax's worker, or the monitor of another machine, is dead before the panic: the judged machine went on in 8 of 8 crashes, and the machine without a monitor is named. `raise status` has no word about a dead worker | 969a6ec05115, a lab commit | not counted |
| [`panic-in-capture`](panic-in-capture/) | The panic comes while virtax takes a point of the machine: the machine went on in 15 of 15 crashes, and stayed silent for 11 to 12 s when it stood still for its point. The point of that moment can stay unready | 969a6ec05115, a lab commit | not counted |
| [`callers-pauses`](callers-pauses/) | Two settings of the caller's own Linux, with lost packets planted: it heard the machine at most 1.0 s after the network was back, and up to 4.7 s after it with the usual setting | 969a6ec05115, a lab commit | not counted |
| [`late-monitor`](late-monitor/) | A monitor that listens late, planted: the older build loses the machine, the newer one does not | 22907e04d, 00354d0e3820 | not counted |
| [`signal`](signal/) | A crash between two steps of handing a packet to a machine, at five places | ee9d613b0 | not counted |
| [`full-kept-disk`](full-kept-disk/) | A crash while the kept disk is full | dffc49451 | not counted |
| [`full-region`](full-region/) | Two machines on kept memory that is too small for both | ae4422a79 | not counted |
| [`region-in-use`](region-in-use/) | What a protected worker tells virtax of its region: a machine of 512 MiB in a region of 1 GiB where virtax ran before, 15 machines of 512 MiB in one of 8 GiB, two on a full region with a crash, a cluster with a plain server beside mine, the installer with 2 of its 355 checks wrong, and the crash with two machines once more | cacfb9306 | not counted |
| [`kept-disk-refused`](kept-disk-refused/) | A server whose kept disk is damaged when it starts | 35828c8be2ca | not counted |
| [`machines-refused`](machines-refused/) | Machines refused after a crash on another processor for want of processors, and one that may grow refused by my module, with what the worker does then | cacfb9306 | not counted |
| [`card-taken-away`](card-taken-away/) | A card is taken away from the running Linux, and then it crashes: before and after a repair | e38305cdf and a later one | not counted |
| [`processors`](processors/) | A crash while a processor of the machine is at one of 17 chosen places in KVM | ac8be1ee6 and older | counted |
| [`registers`](registers/) | A machine without a Linux holds an odd value in every register that it may write, 80 of them, while its virtual server crashes at a named step of KVM or anywhere. Under the QEMU of Ubuntu 24.04 none came back wrong: 22 of 30 rounds are RIGHT, and 8 said nothing and were played again. Under QEMU 11.0.3 five registers of shadow stacks came back as 0 in one round, and under 11.1.4 in none <!-- fact: counted-registers --> | de53afe1b, the 100-round build | counted |
| [`kernels`](kernels/) | Which kernels of Ubuntu a server may have, and why another one is refused. On `7.0.0-44-generic`, an older build of the same line, the machine went on in 3 of 3 crashes with everything installed, and in 10 of 10 rounds with a second program. On `6.17.0-42-generic`, the line before it, my reader needed three repairs. With them the machine went on in 10 of 10 rounds with the second program. With everything installed it was 3 of 3 with the repaired reader in every program, and 3 of 3 before that with the old one in the program that brings the machine back. The release 0c6fcfa0f832 went through one more of each kind on both <!-- fact: kernels-went-on-qemu-0c6fcfa0-0c6fcfa0, kernels-went-on-qemu-6db2bdf1-ba6bb051, kernels-went-on-qemu-6db2bdf1-3ab04ec2, counted-kernel-44, kernels-went-on-qemu-6db2bdf1-e3ee651f, counted-kernel-617 --> | 6db2bdf1b, with `raise-state` and `preflight.sh` of 3ab04ec26 on 7.0.0-44 and of 5bbd5e8cd on 6.17.0-42, there also with `raise-next` and `raise` of 5bbd5e8cd | counted |
| [`change`](change/) | **A side build, not the one that I hand in.** Nothing crashes: `raise patch` gives a virtual server another Linux while its machine runs. The machine went on with the same two connections in 14 of 14 changes, in 14 of 14 of the same series before it, which my own script broke off before its last control, and in 2 of 2 with a larger kept region. These are never added together. A module that cannot read the kept memory is refused <!-- fact: change-again-went-on, change-one-went-on, change-eight-went-on --> | 0eca1af5444e, a lab commit, here `1e70cd4f9733` on the branch `side/patch-day` alone | counted |
| [`images`](images/) | nginx, MySQL, memcached, Vault, Node.js and Java from their makers' images, one crash each: 6 of 6 kept their client's connection, and those that keep something in memory still had it. With virtax v0.1.19 alone 0 of 6 | 0c6fcfa0f832 | counted |
| [`dozens`](dozens/) | 32 small machines on one server, one crash in each round. In the first round 19 of 32 went on: 13 came back and stopped again, because the storage pool was full. In the second one, with a larger pool, 32 of 32 went on, and 0 of 32 with virtax v0.1.19 alone | 0c6fcfa0f832 | counted |
| [`crash-1`](crash-1/) | A quiet machine with one processor, on virtax's monitor and storage server without its worker: 5 of 5 | tree d07d88864c83 | counted |
| [`crash-busy-1`](crash-busy-1/) | The same with two busy processors | tree 6a68cc43e206 | counted |
| [`crash-card-1`](crash-card-1/) | The same with another clock, and with the card's interrupts on another processor | tree 6a68cc43e206 | not counted |
| [`crash-controls-1`](crash-controls-1/) | The same with the clock, the registers or the timer left out, and one round with nothing left out | tree d07d88864c83 | control |
| [`virtax-suite`](virtax-suite/) | virtax's own tests run in one machine while the server under it crashes five times in a row, played twice: 4,703 of 4,703 passed both times. Held against a run with no crash, the first pair is not the same, because one test failed in the run with no crash, and the second is the same. The control lost the machine and its tests | 16489dd1d84f | counted |

## Three virtual servers

| Folder | What it shows | My build | Counts |
| --- | --- | --- | --- |
| [`cluster-ours`](cluster-ours/) | All three crash, three runs: 24 of 24 machines went on | 00354d0e3820 | counted |
| [`one-of-three`](one-of-three/) | One of three crashes, three runs: 12 of 12 went on. One run with virtax v0.1.19 alone beside it: 0 of 4 | 00354d0e3820 | counted |
| [`points`](points/) | One of three crashes, and with virtax v0.1.21 alone its machine starts again from its last saved point. In the second series 6 of 6 came back from it, without what they had done after it. In the first 2 of 6 did, and its page says why. In the 3 rounds with my build nothing was gone | de53afe1b208 | counted |
| [`ways-to-die`](ways-to-die/) | One server is reset, switched off or hangs, with my build and with virtax v0.1.19 alone. After a hang its machines went on with mine. After a reset or without power none did, on both sides. Four more runs, not counted, are about a crash while no second Linux waits: the machines started again from their disks | 35828c8be2ca and older, the four with de53afe1b208 | counted |
| [`elsewhere`](elsewhere/) | A machine is given to another server right after its own crashed: a fault of mine, and its repair | 00354d0e3820, 35828c8be2ca | not counted |
| [`move-held`](move-held/) | The old server crashes in a live move after it gave the machine's state out, sixteen rounds: the machine went on in 12, started from its disk in 1 where it should, and waits for a person in 3 where the new server crashed too. With three more commits it goes on also when both crash and it already ran on the new one, 3 of 3. No second copy ran, and no confirmed line is missing on a disk | f0f2b5ae0; six rounds 181c89747, 138e00415, 542c597b2 | not counted |
| [`missed-freeze`](missed-freeze/) | The cluster misses that the newest part of a machine's disk was closed, and virtax's programs there start again. In the one round of a build without the repair all 957 confirmed lines were lost. With it none is missing in 4 of 4 rounds. Ten rounds before them did not make the fault. Six more are ordinary moves and crashes with the repair, all as expected. Three of a disk that a move had brought do not show what they were for | lab commits: 7aef95a28; the control 592c7376d; two rounds b43d04cb8 | not counted |
| [`cluster-ours-22907e04d`](cluster-ours-22907e04d/) | All three crash, one run with a build from before. It is never added to the others | 22907e04d | not counted |
| [`cluster-ours-one-normal`](cluster-ours-one-normal/) | All three crash, and one of them has nothing of mine that waits | 00354d0e3820 | control |
| [`cluster-plain-old`](cluster-plain-old/) | All three crash with virtax v0.1.19 alone, three runs: 0 of 24. The control in [MORE-TESTS.md](../docs/MORE-TESTS.md) | virtax v0.1.19 alone | control |
| [`cluster-plain-young`](cluster-plain-young/) | The same with machines that are only seconds old: 0 of 24 | virtax v0.1.19 alone | control |
| [`cluster-plain-young-written`](cluster-plain-young-written/) | The same, and Linux writes changed files out early: 0 of 24, but what they wrote at their start is there | virtax v0.1.19 alone | control |
| [`node-line`](node-line/) | What `vx node get` says of a server that may crash: ten cases, and one round with a crash and a restart. No answer was a yes that was wrong. The two rounds before them came to no result, by faults of my scripts | d24c16b48 | not counted |

## The real server, with lab commits made after the 100-round build de53afe1b208

| Folder | What it shows | My build | Counts |
| --- | --- | --- | --- |
| [`rented-5`](rented-5/) | Ten real panics under the four loads of `rented-4`: the machine went on in 10 of 10. The server was not ready for the next crash afterwards, also in 10 of 10 | 0c6fcfa0f832, a lab commit | counted |
| [`rented-6`](rented-6/) | Two crashes in a row with no restart in between: the machine went on in 2 of 2. The second one showed a fault of mine, and I ended the series there | 592c7376d606, a lab commit | counted |
| [`rented-7`](rented-7/) | Six crashes in a row with no restart in between: the machine went on in 6 of 6, and the server made itself ready for the next crash each time. With that switched off the machine was lost with the second crash | daaf1fff1e64, a lab commit | counted |
| [`rented-8`](rented-8/) | Eight crashes in a row of another server with no restart in between: the machine went on in 8 of 8, and the server made itself ready for the next crash each time. With that switched off the machine was lost with the second crash. About 80 minutes before the first crash, in another test, one comeback of this server had failed | 16489dd1d84f, a lab commit, the build before the one that I hand in | counted |
| [`rented-9`](rented-9/) | A row of 100 crashes of the same server under load, with no restart in between: **lost at the second crash**, because the next second Linux stopped in its own start. Ten more crashes to find the cause, not counted: one of them was lost in the same way. [`left-interrupt`](left-interrupt/) has one cause that I showed later | 16489dd1d84f, a lab commit, the build before the one that I hand in | counted |
| [`rented-9-trials`](rented-9-trials/) | Trials after that row, no counted series: a stuck interrupt was seen in one of them, a cause that was seen once. Six rounds of two crashes with a repaired build: **4 held, 1 not known, 1 lost** by a fault in the driver of the network card. The stuck interrupt did not come up in them, so the repair is not shown | b7be05f6d0e3, e713605ff50c and b52297dfcc85, lab commits | not counted |
| [`rented-10`](rented-10/) | 25 crashes of the same server that die in five other ways, each after a usual start: an Oops, a `BUG` in an interrupt, a panic in an interrupt that took a processor out of a machine, a hang, and a panic right before a write. **24 of 25 held.** One is not held, because the test itself judged it too early | 16489dd1d84f, a lab commit, the build before the one that I hand in | counted |
| [`rented-cost-2`](rented-cost-2/) | What keeping a machine costs by itself, beside a machine of the same build that is not kept and beside virtax v0.1.19 alone | 592c7376d606, a lab commit | measured |

## Two rented servers of one cluster

| Folder | What it shows | My build | Counts |
| --- | --- | --- | --- |
| [`rented-cluster`](rented-cluster/) | Two rented servers of one cluster crash at once while the third stays up, by a plan written before the first crash. The one counted run did not pass: the second Linux of one server stopped in the driver of its network card, and its four machines were lost; the rest were not played | 16489dd1d84f | counted |
| [`rented-cluster-practices`](rented-cluster-practices/) | The practice rounds on the same servers before it: one broke off before its crash, and one with the counted run's shape passed | 16489dd1d84f | not counted |

## On branches of their own

These five are public and not in this folder yet. Each has its page, its plan and its raw files on a branch. One of them was lost, one was not as expected in its first round, in one a run did not pass, and one is a control.

- [`again/beacon/day`](https://github.com/StephenSook/as-you-were/blob/340fbf28f82296d096cf3edfad43b393eb2d9d64/results/again/beacon/day/README.md): one virtual server was to crash for 24 hours, with no restart in between. **LOST** at crash 1,083, after 12 h 41 min. The 1,082 before it were held. After the last one the machine did not look at its memory within 60 s. [Report 2889](https://github.com/boxd-sh/virtax/issues/2889) is a lead to the cause. virtax repaired it in [v0.1.26](https://github.com/boxd-sh/virtax/releases/tag/v0.1.26). This tree is virtax v0.1.19 and does not have that repair. The build is 16489dd1d84f, a lab commit. Counted. <!-- not a result: its own page and raw files are on that branch -->
- [`lab-plain-0.1.25`](https://github.com/StephenSook/as-you-were/blob/355b43b9f483222e79af3ac27fbfe2ea2d7b5105/results/lab-plain-0.1.25/README.md): virtax v0.1.25 alone, one crash of a virtual server: the machine was **LOST**, as it has to be without my changes. A control. <!-- not a result: its own page and raw files are on that branch -->
- [`sentence`](https://github.com/StephenSook/as-you-were/tree/0002b7961b0e07b51152268a827c807c5779d0b3/results/sentence): a language model streams an answer while its virtual server panics, in two rounds with a plan each. By its plan round 1 was **NOT AS EXPECTED**: the answer came to its end over the same connection, but the silence had two parts, 4.882 s and 2.075 s, and by the plan every pause but one has to be shorter than 2 s. Round 2 **WENT ON**, silent for 6.849 s. In both, the answer with virtax v0.1.19 alone stopped. The build is 16489dd1d84f, a lab commit. Not counted. <!-- not a result: its own page and raw files are on that branch -->
- [`cluster-spread`](https://github.com/StephenSook/as-you-were/blob/c09f947bfeb84ca2179f06043d5e32aa2d7140d6/results/cluster-spread/README.md): the three virtual servers of a cluster crash one after the other, all within a minute. 29 of 30 runs passed, and 232 of 240 machines count as gone on: run 27 did **NOT PASS**, because it failed before its ninth machine was made. With virtax v0.1.19 alone 0 of 3 runs passed, and none of 24 machines went on; 22 of those 24 rounds count. The build is 0c6fcfa0f832, an earlier one than the build that I hand in. Counted. <!-- not a result: its own page and raw files are on that branch -->
- [`on-0121`](https://github.com/StephenSook/as-you-were/tree/38bd164d804b261055495e23ef88cf091f51876b/results/on-0121): my changes on virtax v0.1.21 in place of v0.1.19, three crashes of a virtual server: 3 of 3 passed. No round of virtax v0.1.21 alone was played beside them. The build is 036859a4f. Counted. <!-- not a result: its own page and raw files are on that branch -->

## The real server, with earlier builds

| Folder | What it shows | My build | Counts |
| --- | --- | --- | --- |
| [`rented-1`](rented-1/) | Three crashes: 3 of 3 went on | 35828c8be2ca | counted |
| [`rented-controls-1`](rented-controls-1/) | The same server with virtax v0.1.19 alone, and with a part of mine left out: 0 of 3 | 35828c8be2ca | control |
| [`metal`](metal/) | What cards, drives and memory of two rented servers do around a crash, most of it with throwaway programs from before there was a product | several | counted |

## Storage

| Folder | What it shows | My build | Counts |
| --- | --- | --- | --- |
| [`disk-forgets-2`](disk-forgets-2/) | The power is cut 60 times, on drives that forget all or part of what was not flushed: 0 of 328,119 confirmed blocks lost. Built from 3862bc7ddb6c, and its folder `virtax/` is that of 59704e324c85 | 231908b2ee70 | counted |
| [`disk-forgets`](disk-forgets/) | The same with an older build: 0 of 308,190 | e7b5a6224 | counted |
| [`disk-power`](disk-power/) | The same on drives that forget nothing: 0 of 58,182. Without my part, or with virtax v0.1.19 alone, blocks are lost | 9527884d4 | counted |
| [`disk-kept`](disk-kept/) | Seven kinds of rounds in which the server of a disk crashes, 28 in all: nothing went wrong | tree 39995fde18ce | counted |
| [`disk-refused`](disk-refused/) | A disk whose log or pool is damaged or gone has to be refused: 5 of 5 | tree 39995fde18ce | counted |
| [`disk-refused-kept`](disk-refused-kept/) | One start in between has ordinary memory in place of the kept disk: 5 of 5, nothing lost | tree 01635c219ddf | counted |
| [`disk-given-away`](disk-given-away/) | A disk is given to another server while its old one still writes: 240 of 240 right | 830e0294c | counted |
| [`disk-server-killed`](disk-server-killed/) | The process of the disk server is killed or loses its link at any moment, 20,500 runs: in none did a machine read a byte that it may not see. A test plays the machine and the monitor | tests on de53afe1b | counted |
| [`disk-takeover`](disk-takeover/) | How long a disk is away when virtax's own storage server takes it over again, 20 times | fbfccbe62 | measured |
| [`disk-takeover-waits-for-word`](disk-takeover-waits-for-word/) | The same with one repair taken out | fbfccbe62, one repair less | control |
| [`disk-write-time`](disk-write-time/) | How long one write takes, with and without what As You Were keeps | fbfccbe62 | measured |
| [`disk-short-count`](disk-short-count/) | A disk whose log is shorter than what was answered, planted: it stays refused | 3862bc7dd | not counted |
| [`disk-replugged`](disk-replugged/) | A disk is plugged in again while virtax is still letting it go ([issue 2062](https://github.com/boxd-sh/virtax/issues/2062)), with virtax v0.1.20 and v0.1.21 alone and with a build of mine | f8ffffaf5 | not counted |
| [`silent-monitor-1`](silent-monitor-1/) | virtax's worker is started again while the monitor of a running machine is slow to answer, and lets the machine's disk go ([issue 2164](https://github.com/boxd-sh/virtax/issues/2164)) | virtax v0.1.19 alone | not counted |
| [`silent-monitor-2`](silent-monitor-2/) | The same test before and after virtax's own repair of it: the disk was let go in 5 of 5 turns before, and in none of 5 after | virtax's main branch alone | counted |
| [`reports-replayed`](reports-replayed/) | Nine of my first ten reports to virtax that its makers confirmed, played again on newer releases, all but 2966: eight of the faults were not seen again, six on v0.1.25 and two on v0.1.26. In the ninth a connection is no longer reset, but a download still stops | virtax v0.1.19, v0.1.20, v0.1.21, v0.1.25 and v0.1.26 alone | not counted |

In the next folders one thing of mine is broken on purpose, and the test has to see it. The names of the patches are in [`tests/rounds/disk-broken`](../tests/rounds/disk-broken/).

| Folder | What is broken | Seen in | Counts |
| --- | --- | --- | --- |
| [`disk-control-answer-once`](disk-control-answer-once/) | The worker's answer is kept once and never brought up to date | 1 of 1 | control |
| [`disk-control-cached-writes`](disk-control-cached-writes/) | A write is confirmed before it is on the drive | 2 of 2 | control |
| [`disk-control-pool-made-anew`](disk-control-pool-made-anew/) | A pool that is gone is made anew | 3 of 3 | control |
| [`disk-control-unmarked`](disk-control-unmarked/) | How much was answered is written down nowhere | 2 of 2 | control |
| [`disk-control-unprotected-cached`](disk-control-unprotected-cached/) | Without the kept part a write is confirmed too early. One round ended before it could show it | 2 of 3 | control |
| [`disk-control-unsynced-recovery`](disk-control-unsynced-recovery/) | A log read after a start is taken as written | 1 of 1 | control |
| [`disk-control-word-not-kept`](disk-control-word-not-kept/) | The word that another server has the disk is not kept | 1 of 1 | control |
| [`disk-list-thrown-away`](disk-list-thrown-away/) | The list of open requests is thrown away at the crash | 1 of 4 | control |
| [`disk-list-thrown-away-2`](disk-list-thrown-away-2/) | The same, played again | 8 of 10 | control |

## The network

| Folder | What it shows | Build | Counts |
| --- | --- | --- | --- |
| [`net`](net/) | The network of a crashed server: callers' connections, the objects that make it up, and what is said when a part is missing. Its page names the counted rounds and the controls | several of mine | counted |
| [`nudge`](nudge/) | A program that tells callers after a comeback that they can send again at once: two turns of crashes did not show that they wait less with it, so I took it out. It is not in the source any more | de53afe1b with this program | counted |
| [`nested-answers`](nested-answers/) | Answers that take more than a second on public computers, with my build and with virtax v0.1.19 alone | f8ffffaf5 | not counted |
| [`silence-1`](silence-1/) | Does a caller hear of it when nothing answers for a machine any more? On one server: no | virtax v0.1.18 alone | not counted |
| [`silence-cluster-1`](silence-cluster-1/) | The same in a cluster: no | virtax v0.1.18 alone | not counted |
| [`silence-cluster-removed-1`](silence-cluster-removed-1/) | The same once the machine is removed: yes, a reset | virtax v0.1.19 alone | not counted |
| [`outbound-reset`](outbound-reset/) | A connection that a moved machine opened itself is reset when its old server is started again: 3 of 3, and not in the one round without a restart. Reported as [issue 2172](https://github.com/boxd-sh/virtax/issues/2172) | virtax v0.1.21 alone | not counted |
| [`behind-0.1.18`](behind-0.1.18/) | Does a worker follow its cluster again after its server crashed? 3 of 3, but 0 of 3 when it still owed an answer | virtax v0.1.18 alone | counted |
| [`behind-0.1.19-crash`](behind-0.1.19-crash/) | The same: 10 of 10 | virtax v0.1.19 alone | counted |
| [`behind-0.1.19-held`](behind-0.1.19-held/) | The same when it still owed an answer: 3 of 3 | virtax v0.1.19 alone | counted |

## Strict machines, whose answers wait at a gate

This part is in work: the tests close the gate, and no worker does yet. [`docs/HOLD.md`](../docs/HOLD.md) says how far it is.

| Folder | What it shows | My build | Counts |
| --- | --- | --- | --- |
| [`hold-1`](hold-1/) | Answers wait while the gate is closed, and leave in their order when it opens | on virtax v0.1.18 | not counted |
| [`hold-control-1`](hold-control-1/) | The same round with a machine that has no gate | on virtax v0.1.18 | control |
| [`still-1`](still-1/) | One moment for a save, taken while the machine is busy | 736f58190 | measured |
| [`still-2`](still-2/) | The same with a newer build | 33f3a9771 | measured |
| [`save-cost-1`](save-cost-1/) | What one save costs with virtax's own parts | virtax v0.1.18 alone | measured |
| [`burst-1`](burst-1/) | What the gate costs when many answers come at once | on virtax v0.1.18 | measured |
| [`keep-calls-1`](keep-calls-1/) | A machine that is not strict makes the same calls to the kernel as with virtax's own monitor | on virtax v0.1.18 | not counted |
| [`strict-kicks-1`](strict-kicks-1/) | What it costs that the monitor hears of each waiting frame: looked for and not found | 11ed0a59c, ee9d613b0 | not counted |
| [`strict-minute-waits-1`](strict-minute-waits-1/) | Why an echo waited for seconds | 11ed0a59c, ee9d613b0 | not counted |
| [`strict-minute-control-1`](strict-minute-control-1/) | Two older monitors in the same test, one of them with a wrong repair | 1b3100692, ee9d613b0 | control |
| [`strict-two-joins-1`](strict-two-joins-1/) | A pause and a resume while the monitor joins a disk again. `docs/LIMITS.md` says what comes of it | 9f17fa828 | not counted |

## Parts of the way back, each by itself

| Folder | What it shows | My build | Counts |
| --- | --- | --- | --- |
| [`module`](module/) | The tests of my kernel module: a crash at each of its steps, and what it costs. With the 100-round build: `crash-steps-de53afe1b.txt` has a crash at each step, and `crashes-de53afe1b.txt` 56 cases, and the five that failed first because the test was older than the module. In `suite.txt`, virtax's own test `reading::a_running_machines_memory_is_read_through_the_module_and_through_a_mapping` returns at once because no running machine is named, and is counted as passed in each of the seven runs that have it | several, and de53afe1b208 | counted |
| [`state-4`](state-4/) | Is what I read of a machine what virtax itself saves of it? Compared byte by byte, with a control | tree f7d24abf13b8 | counted |
| [`state-1`](state-1/) | The same, played before it | tree 3a6c821898a0 | counted |
| [`state-2`](state-2/) | The same, played before it | tree 2cc31b57274d | counted |
| [`stops`](stops/) | An access to a device is made once, although its monitor was stopped in the middle: 200 of 200 | tree a64ffef5e2b3 | counted |
| [`stop-check`](stop-check/) | Does a machine ever go on beside a processor that did not stop? The faults are planted | 35828c8be2ca, deb27b29e, ac8be1ee6 | not counted |
| [`traps`](traps/) | Traps that a machine misses without a crash, with my build and with virtax v0.1.19 alone | 35828c8be2ca | not counted |
| [`traps-below`](traps-below/) | Where those traps are lost: below the server. In `after-a-crash` are ten crashes with a build of mine | virtax v0.1.19 alone, and mine | counted |
| [`hooks`](hooks/) | Which functions of the kernel my module follows, and how long it takes to begin | 35828c8be2ca, cac01f198 | measured |
| [`two-hooks`](two-hooks/) | Two of the hooks that virtax could offer, each built as a patch and tried once on a virtual server | virtax v0.1.19 with the two patches | not counted |
| [`exchange-gap`](exchange-gap/) | How long a server has no second Linux while another one is loaded | dffc49451 | measured |
| [`watching-cost`](watching-cost/) | What my own look at the server costs, before and after a repair | 9f075e0ac, ee9d613b0, f8ffffaf5 | measured |
| [`place`](place/) | Does the second Linux find a place in memory at each start? | 75e1748a9 | measured |
| [`cold-starts`](cold-starts/) | Has a server its kept disk after the power was off? 50 of 50 starts | dffc49451 | counted |
| [`zeros-at-the-start`](zeros-at-the-start/) | With UEFI the second Linux writes 16 zeros at its start into memory that can be a machine's. Made to happen twice, and with a repair no byte changed in the same two rounds | tree 652f43f19da6 | not counted |
| [`boot`](boot/) | Ubuntu loses `/boot` at some starts after a crash, also without anything of mine, and what helps | my rule for udev alone | measured |
| [`idle`](idle/) | Six virtual servers with nothing to do: a fault of QEMU, and how it is kept out | none | not counted |
| [`stopped-try`](stopped-try/) | `./try` is stopped with Ctrl+C in each of its steps | 00354d0e3820 | not counted |

## Public computers

| Folder | What it shows | Build | Counts |
| --- | --- | --- | --- |
| [`github-both-halves`](github-both-halves/) | `./try` on a computer of GitHub, both halves, one crash each: with virtax v0.1.19 alone the machine lost everything, with the build that I hand in it carried on | 969a6ec05115, and virtax v0.1.19 alone | not counted |
| [`hosts-proof`](hosts-proof/) | The script with which virtax's makers prove a release, on computers of GitHub, with virtax v0.1.19 alone and with the virtax of my build. It crashes nothing. On Intel both passed in 6 of 7, on an AMD EPYC 9V45 virtax alone in 3 of 4 and my build in 4 of 4, on an EPYC 9V74 virtax alone in 3 of 9 and my build in 1 of 10, and on an EPYC 7763 neither | 969a6ec05115, and virtax v0.1.19 alone | counted |
| [`github-ours`](github-ours/) | Crashes on computers of GitHub: 21 of 22 judged ones went on, one is LOST, eleven have no verdict | 9f075e0ac7ff | counted |
| [`github-plain-0.1.21`](github-plain-0.1.21/) | The same crash with the virtax that came out that day: the machine was lost in 4 of 4 judged ones | virtax v0.1.21 alone | control |
| [`github-plain-0.1.24`](github-plain-0.1.24/) | The same crash with the newest virtax of 27 December: the machine was lost in 4 of 4 judged ones | virtax v0.1.24 alone | control |
| [`lab-plain-0.1.26`](lab-plain-0.1.26/) | The same crash with the virtax of 29 December, once, on a virtual server of a test computer: the machine was lost | virtax v0.1.26 alone | control |
| [`github-plain-0.1.29`](github-plain-0.1.29/) | The same crash with the newest virtax of 31 December, on computers of GitHub again: the machine was lost in 5 of 5 judged ones | virtax v0.1.29 alone | control |
| [`github-plain-0.1.30`](github-plain-0.1.30/) | The same crash with the newest virtax of 1 January, on computers of GitHub again: the machine was lost in 4 of 4 judged ones | virtax v0.1.30 alone | control |
| [`github-daily-silent-later`](github-daily-silent-later/) | The run of each day of 28 December: the machine lost everything, and the one that was started anew fell silent later | virtax v0.1.19 alone | not counted |
| [`github-daily-silent-before`](github-daily-silent-before/) | The run of each day of 29 December: the machine fell silent before a crash was ordered, so there is no result | virtax v0.1.19 alone | not counted |
| [`github-daily-silent-a-while`](github-daily-silent-a-while/) | The run of each day of 30 December: the machine lost everything, and the one that was started anew answered nothing for 29 s later | virtax v0.1.19 alone | not counted |
| [`github-long`](github-long/) | A longer look on 200 computers of GitHub: 64 of 64 judged crashes went on, and each first caller was answered until 600 s after the crash. 54 more rounds have no verdict, among them all 46 on an AMD EPYC 7763, the processor of the round that was lost in `github-ours` | 969a6ec05115 | counted |
| [`moments`](moments/) | Two moments for a crash, on computers of GitHub. While a machine starts its program for the first time: it went on and the program was started once after 21 of 21 crashes. Again, while the second Linux is bringing the machine back: no machine went on, and 22 of 22 were started again from their disk, with the last question on it that they had confirmed | 969a6ec05115 | counted |
| [`first-answer`](first-answer/) | How long a new machine takes to its first answer there, and whether its program starts twice | 9201a574d, f8ffffaf5, and virtax v0.1.19 alone | not counted |
| [`started-twice`](started-twice/) | The same on my test server with a slow drive | 9201a574d, and virtax v0.1.19 alone | not counted |
| [`silent`](silent/) | Why a caller heard nothing more after a crash: each packet of one job | virtax v0.1.18 alone | not counted |
| [`silent-before`](silent-before/) | A test server that stopped answering before any crash was asked for | virtax v0.1.18 alone | not counted |
| [`try-boxd`](try-boxd/) | `./try` from nothing on a boxd machine | virtax v0.1.18 alone | control |
| [`try-boxd-2`](try-boxd-2/) | The same, played again | virtax v0.1.18 alone | control |
| [`try-boxd-3`](try-boxd-3/) | The same, played again. The time on the page of numbers is from here | virtax v0.1.18 alone | control |
| [`try-github-1`](try-github-1/) | `./try` on a computer of GitHub | virtax v0.1.18 alone | control |
| [`try-github-2`](try-github-2/) | The same on another computer | virtax v0.1.18 alone | control |
| [`try-github-3`](try-github-3/) | The same on another computer | virtax v0.1.18 alone | control |
| [`try-github-4`](try-github-4/) | The same on another computer | virtax v0.1.18 alone | control |
| [`try-github-5`](try-github-5/) | The same on another computer | virtax v0.1.18 alone | control |
| [`try-github-6`](try-github-6/) | The same on another computer | virtax v0.1.18 alone | control |
| [`try-github-7`](try-github-7/) | The same on another computer | virtax v0.1.18 alone | control |
| [`try-github-8`](try-github-8/) | The same on another computer | virtax v0.1.18 alone | control |
| [`try-github-9`](try-github-9/) | The same on another computer | virtax v0.1.18 alone | control |
| [`try-github-10`](try-github-10/) | The same on another computer | virtax v0.1.18 alone | control |
| [`try-github-11`](try-github-11/) | The same on another computer | virtax v0.1.18 alone | control |

## Controls with virtax alone, on one virtual server

| Folder | What it shows | Which virtax | Counts |
| --- | --- | --- | --- |
| [`plain-0.1.19-1`](plain-0.1.19-1/) | The server crashes, and the machine starts anew: the left column of the table in [EARLIER-BUILDS.md](../docs/EARLIER-BUILDS.md#on-virtual-servers) | v0.1.19 | control |
| [`plain-0.1.19-2`](plain-0.1.19-2/) | The same, played again | v0.1.19 | control |
| [`plain-0.1.19-3`](plain-0.1.19-3/) | The same, played again | v0.1.19 | control |
| [`plain-0.1.19-calm`](plain-0.1.19-calm/) | The same round without a crash: the machine kept what it had | v0.1.19 | control |
| [`plain-1`](plain-1/) | The server crashes, with the virtax before that | v0.1.18 | control |
| [`plain-2`](plain-2/) | The same, played again | v0.1.18 | control |
| [`plain-3`](plain-3/) | The same, played again | v0.1.18 | control |
| [`plain-calm`](plain-calm/) | The same round without a crash | v0.1.18 | control |
| [`witness-checks`](witness-checks/) | The programs that judge my build, on virtax alone: three crashes, three restarts and three rounds without either. 0 of 117 writes confirmed before a crash were on the disk | v0.1.19 | control |
| [`witness-packets`](witness-packets/) | The same with the head of each packet recorded | v0.1.19 | control |
| [`witness-packets-no-right`](witness-packets-no-right/) | The same by a caller who may not record packets | v0.1.19 | control |
| [`witness-silent`](witness-silent/) | A connection is cut, and a machine is stopped: the judges have to say FAIL | v0.1.19 | control |
| [`run-plain`](run-plain/) | One such round, packed | v0.1.19 | control |
| [`bench-plain`](bench-plain/) | How far two equal sides of my speed test differ, one after the other | v0.1.18 | measured |
| [`bench-paired`](bench-paired/) | The same with both sides by turns | v0.1.18 | measured |

Both speed tests were played on 23 December 2026 with a `bench.py` that was not committed yet, 3 and 2 minutes after the commit that their `meta.json` names. So the sums of `bench.py` and `test_bench.py` there are not those of that commit. The `bench.py` of `bench-plain` is in `5bfa2afa280d` and that of `bench-paired` in `b9214527da53`, the commit that brought its files. The `test_bench.py` of both is in no commit of this history. <!-- not a result: when two tests were played -->

## Set aside

| Folder | What it is | Counts |
| --- | --- | --- |
| [`superseded`](superseded/) | Rounds with earlier versions of my witness. No fact is made from them. They stay because they happened | not counted |

## Files beside the folders

| File | What it is |
| --- | --- |
| [`facts.json`](facts.json) | Each number that a text may give, with its raw file and that file's hash. Made by `tests/facts.py` |
| [`import.txt`](import.txt) | The proof that virtax came in unchanged. Made by `tests/import.sh` |
| [`watched.txt`](watched.txt) | How long the old connections of each series were watched after the machine was back |
| [`WHERE.md`](WHERE.md) | Where each series ran: on a real server, on virtual ones, or on none. `tests/rounds/test_where.py` holds each row against the files |
| [`ten-github.txt`](ten-github.txt) | Ten jobs of `./try` on computers of GitHub with virtax v0.1.18 alone |
| [`ten-github-2.txt`](ten-github-2.txt) | Ten later jobs, which recorded the packets and the console too |
