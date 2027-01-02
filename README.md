# As You Were

I made a rented virtax server's own Linux panic, the one under all its machines. **The virtual machine on it kept its memory, and a caller on another server got its next answer on the same TCP connection.** Of the machine's 512 MiB of memory its own program looks at 80, and it found no wrong page. <!-- not a result: settings of the machine and of its program --> The server's own Ubuntu kernel, loaded a second time with `kexec`, took over and let the machine go on. There is no kernel patch: my code in the kernel is in virtax's own module. The rest is [mostly in virtax's worker](docs/HOOKS.md#what-i-changed-in-it) and in my programs in [`raise/`](raise/). It is for KVM on AMD, and installing it takes a restart.

<!-- picture slot: the poster of the film, with a link to the film -->

<a href="https://youtu.be/usq4B-0tlP0"><img alt="The poster of film 19: As You Were, over a drawing of one server in three dimensions, with the words: The server's Linux crashes. Its machines go on." src="docs/pictures/poster-19.webp" width="960"></a>

*[The film](https://youtu.be/usq4B-0tlP0), 2 minutes 58 seconds: a real crash of my live series, then a drawing of how it works, then the counts and the limits. [What each scene shows, and what it does not](docs/FILM.md).* <!-- not a result: the length of the film file -->

<a href="https://stephensook.github.io/as-you-were/">
<picture>
<source media="(max-width: 640px)" srcset="docs/pictures/moving-narrow.svg">
<img alt="Two panics of a real server's Linux, seen by a caller on another server. With virtax v0.1.19 alone the connection is lost: answer 672 is the last, the caller waits 68,465 ms, and a TCP reset comes later. With As You Were, build 59704e324c85, answer 637 comes 1,931 ms after answer 636, on the same TCP connection. The VM keeps running." src="docs/pictures/moving.svg"> <!-- not a result: read from the raw files of the two rounds by tests/pictures/moving.py -->
</picture>
</a>

*The picture shows [an older build](docs/EARLIER-BUILDS.md), `59704e324c85`: its caller waited 1,931 ms. With the build that I hand in the one who asks waited 1,988 to 3,972 ms in [the trial](results/rented-11/README.md#the-rounds) on the second server, and longer on the third.* <!-- not a result: read from the files of both, held by tests/pictures/moving.py and tests/rounds/test_readme.py -->

[The website](https://stephensook.github.io/as-you-were/) replays one such crash at real speed, from its recording.

**Judging this? One minute:** [the table below](#what-was-crashed-and-what-was-held), [the live page](https://stephensook.github.io/as-you-were/live/) where a real server crashes every two hours, and [one crash of an older build, replayed](https://stephensook.github.io/as-you-were/). **Three more:** [the limits](#limits), [the code, step by step](docs/DESIGN.md#how-a-comeback-goes), and [one command](#count-its-crashes-again) that counts the crashes of this build again.

**Reading the code? Five minutes:** [`virtax/worker/kernel/c/crash.c`](virtax/worker/kernel/c/crash.c), my file in virtax's kernel module that writes down each processor's state at the panic (1,320 lines). Then [`raise/first/src/main.rs`](raise/first/src/main.rs) and [`raise/next/src/main.rs`](raise/next/src/main.rs), the way back from the start of the second Linux to a machine that goes on (579 and 975 lines). <!-- not a result: counted with wc -l --> **The virtax that I changed** is in [`virtax/`](virtax/), whole and as source: virtax v0.1.19 with my changes in 311 of its files ([where it comes from](docs/VIRTAX-IMPORT.md), [what I changed](docs/HOOKS.md#what-i-changed-in-it)). My own programs are in [`raise/`](raise/). <!-- not a result: counted with git diff --numstat against the import -->

| Question | Where the answer is |
| --- | --- |
| What does it do with virtax? | When a virtax server's own Linux panics, the machines on it go on where they were, on the same server, with their memory and their open connections, but for the cases in [the limits](#limits). [Step by step](docs/DESIGN.md#how-a-comeback-goes), and [what I changed in virtax](docs/HOOKS.md#what-i-changed-in-it) |
| How hard is the problem? | One Linux has to hand running machines to the next, and ten things go wrong there. Each has its cause, what I do, and its test: [the hard parts](docs/DESIGN.md#the-hard-parts) |
| How well is it built? | The plans were public before their runs, a series that fails keeps its row, and three counting programs of mine count the crashes of this build. [The tests](docs/TESTS.md), and the plans with their outcomes, for [this build](#the-final-test-the-build-that-i-hand-in) and for [those before it](docs/EARLIER-BUILDS.md) |
| What does it cost on a day without a crash? | [The price](#the-price) |
| How do I run it? | [Try it](#try-it), or [install it](docs/INSTALL.md); `bash raise/install/remove.sh` [takes it back](docs/INSTALL.md#how-to-take-it-back) |
| Did I find faults in virtax? | [Eleven](#faults-i-found-in-virtax), ten in tests and one by reading. virtax's engineers confirmed all eleven. Nine are repaired in virtax's releases, 2172 in part, and the eleventh was not yet on 1 January 2027 |
| What else is there? | [What to read next](docs/README.md) |

## What was crashed, and what was held

| Build | What was crashed | Held | Lost, or did not pass | Longest silence of a caller |
| --- | --- | --- | --- | --- |
| **The one that I hand in**, [`fb0fea232ff3`](https://github.com/StephenSook/as-you-were/commit/fb0fea232ff3f43ffaa124975815978608cbe777) | The second rented server, twice in a row under load, ten times | [10 of 10](results/rented-11/README.md) rounds of a trial | None | 3,972 ms <!-- fact: rented-11-rounds-held, rented-11-silent --> |
| The same, its counted series | That server, dying in five other ways, five times each | [23 of 25](results/rented-12/README.md) | 2 [**did not pass**](results/rented-12/README.md#what-was-not-held), both hangs: one of my three counting programs could not tell | 3,982 ms, <!-- not a result: the sum of five ways and the silence of the loaded machine, counted on its own page --> and 61,962 ms with a hang <!-- fact: rented-12-lockup-silent-every --> |
| The same, its longest series | A third rented server, of a close kind (an AMD EPYC 4345P with 16 processors, where the two before had a 4245P with 12), twice in a row under load, fifty times | [50 of 50](results/rented-13/README.md) rounds | None | 14,692 ms after a first crash, and 3,686 ms after a second <!-- fact: rented-13-rounds-held, rented-13-first-asks, rented-13-second-asks --> |
| virtax v0.1.19 alone, beside the earlier build | The second rented server, one crash in each of three runs | - | [**Lost** in 3 of 3](results/rented-9/README.md#the-control-that-has-to-fail) | For good <!-- not a result: counted on its own page --> |

**And a newer virtax alone?** [With virtax v0.1.30 alone](results/github-plain-0.1.30/README.md), the newest release when I played it on 1 January 2027, on public computers of GitHub, in 4 of 4 judged rounds the connection was reset, the machine started anew and the value in its memory was gone. <!-- fact: plain-0.1.30-lost --> It was the same with v0.1.21, v0.1.24 and v0.1.29 on such computers ([each of them](docs/TESTS.md#githubs-public-computers)).

**Held:** the machine went on with its memory and its open connections, and my counting programs say so: three for the build that I hand in, two or three for the earlier ones. For the memory they go by the machine's own program, which looks at a part of it. **Counted series:** its plan says before the first crash how many there are and what counts. **Trial:** it has a plan too, and goes into no count.

**This tree is the build that I hand in:** `virtax/` and `raise/` are the files of commit `fb0fea232ff3`, but for [5 files of tests and examples](docs/COMMITS.md#where-this-tree-is-not-the-build-that-i-hand-in). The result pages use lab ids: `969a6ec05115` = `fb0fea232ff3` and `16489dd1d84f` = `4f9ad36f5f32`, [the same trees](docs/COMMITS.md). [Its release](https://github.com/StephenSook/as-you-were/releases/tag/build-969a6ec05115) has the lab id in its name, `build-969a6ec05115`. `git rev-parse fb0fea232^{tree}` says `92ec98fa6e149957a961c156c00c8f9c03e33a6b`. That needs the whole history: a clone made with `--depth 1` lacks the commit and says "unknown revision". The release's [`compared.txt`](https://github.com/StephenSook/as-you-were/releases/download/build-969a6ec05115/compared.txt) holds the programs built from both ids against each other. <!-- not a result: git diff --name-only of the two, held by tests/ci/test_one_crash.py -->

**The servers ran the release itself:** line 2 of [`results/rented-11/what.txt`](results/rented-11/what.txt#L2), and of the same file in `rented-12` to `rented-15`, is the SHA-256 of the release's own [`release.txt`](https://github.com/StephenSook/as-you-were/releases/tag/build-969a6ec05115), which names the archive of programs with its hash. Each crash console names the real board too, for example `Hardware name: Supermicro AS -3015MR-H10TNR` on [line 6 of the first round's console](results/rented-11/round-1/console-A.txt#L6) ([where each series ran](results/WHERE.md)). <!-- not a result: file, line and board names, held by the files linked here -->

**New in this build:** it ends interrupts that waited when Linux died and that the next Linux never ended, goes on when an old timer gives no tick, and starts the ports of a network card in turn.

[Where each series ran](results/WHERE.md): 28 folders of results are from a real server, 27 from virtual ones on GitHub's computers, and 138 from virtual ones on test computers. <!-- not a result: the first table of that page, held by tests/rounds/test_where.py -->

**In the first two rows the build that I hand in met 45 crashes, and both machines went on in each.** For the machine that is asked, all three of my counting programs say so in 43, and two of them in the other 2. The third could not tell, so those two rounds are not held. For the loaded machine [one check](results/rented-9/programs/loads.py) says so in all 45, and the three do not look at it. The program that counts each series reads its record again. In round 5 of the trial I logged in once by hand, against its plan, and only read. <!-- not a result: counted by tests/rounds/test_readme.py -->

**On the third server the 50 rounds, 100 crashes, are all held, and the callers waited longer.** After the first crash of a round the one who asks heard nothing for 14.4 s in the middle, and the one who only listens for 7.9 s. <!-- fact: rented-13-rounds-held, rented-13-crashes-held, rented-13-first-asks-half-s, rented-13-first-listens-half-s --> [The second Linux waits 5 s there](results/rented-13/README.md#why-the-first-silence-is-longer-here) for a USB controller that no longer answers. <!-- not a result: what its kernel says --> That controller is away until the next crash. After that one it worked again in 50 of 50 rounds, with no usual start between. <!-- fact: rented-13-second-back --> No stuck interrupt came, so these rounds show nothing about that repair. <!-- not a result: the fact rented-13-stale is 0 -->

<a href="docs/pictures/README.md#squares">
<picture>
<source media="(max-width: 640px)" srcset="docs/pictures/squares-narrow.svg">
<img alt="One square for each of the 145 crashes of the build that I hand in, on two rented servers, in three groups: the trial, the counted series, and the third server. Each square has the longer silence of its two callers, in seconds. The two squares with an outline are the hangs that are not held." src="docs/pictures/squares.svg" width="960"> <!-- not a result: drawn from the files of each round by tests/pictures/squares.py -->
</picture>
</a>

*[One square for each of these 145 crashes](docs/pictures/squares.svg) of the build that I hand in, coloured by the longer silence of the two callers. The third server's 100 are a group of their own. The two with an outline are the hangs that are not held.* <!-- not a result: drawn from the files of each round by tests/pictures/squares.py -->

**Raw lines of its trial,** round 9: [the second panic](results/rented-11/round-9/console-A.txt#L98), [the interrupt that was left, and ended](results/rented-11/round-9/console-A.txt#L142), [both machines went on](results/rented-11/round-9/console-A.txt#L190), and [the count of the caller that asks](results/rented-11/round-9/own-count.txt#L1).

**The first crash of that trial,** in ms from the NMI that stops the other processors ([its steps](results/rented-11/round-1/second-linux.txt)): 904 the second kernel is up and the machine is written down for virtax's worker, 1,218 the drives are there, 1,759 the network card, 1,789 the machine runs in its new monitor. The worker itself starts some seconds later. The caller had its next answer 2,094 ms after the last one. <!-- not a result: one crash, held to its files by tests/rounds/test_readme.py -->

[Eight earlier tests](#history-the-earlier-builds): in one of them all was held. In each of the others something was lost, not held or did not pass.

Each machine on a rented server in this table, and in that of the earlier tests, had 512 MiB of memory. Under load there were two: one was asked, and one wrote about 25 MiB a second to its disk: [a setting](results/rented-9/programs/loads.py#L36), and 24.9 to 25.2 by its own count between the silences. <!-- not a result: settings of the tests, from their plans and programs, and a rate held by tests/rounds/test_claimed.py -->

## The live page

**See it run:** from 1 January 2027, 12:00 UTC, until 4 January I crash a rented server every two hours, and [the live page](https://stephensook.github.io/as-you-were/live/) shows each time what became of the machines on it. It is the third server of the table above. The 33 crashes were [planned in public](results/live-1/before.md) before the first one, and each comes after a usual start. What came of crashes 1 to 12 is in [`results/live-1`](results/live-1/) too: 12 of 12 held, and none was lost. Crashes 13 to 33 stand on the live page only until the judging is over ([why](results/live-1/changes.txt)). <!-- not a result: a plan with its dates, and the words of crashes 1 to 12 counted in results/live-1/now.json -->

<!-- picture slot: a still of the live page, with its day and time -->

<a href="https://stephensook.github.io/as-you-were/live/">
<img alt="The live page on 2 January 2027 at 01:19 UTC. Its headline says: I crash a real server every two hours. Below it: Live, last news 01:17 UTC, and the next planned crash at 02:00 UTC. The last recorded crash, of 2 January at 00:00 UTC, is HELD, with a longest silence of 14.60 s, 3 of 3 connections open and 0 confirmed numbers missing. Six lines of the server's console stand under it. The count above the schedule says: rounds begun so far 7, HELD 7, NOT HELD 0, LOST 0." src="docs/pictures/live-page.png"> <!-- not a result: what the live page said at that moment, in its own words -->
</a>

*The live page as it stood on 2 January 2027 at 01:19 UTC, after crash 7. [The page itself](https://stephensook.github.io/as-you-were/live/) has what came since.*

## Without my build

In virtax's own words on [a worker that fails](https://docs.virtax.dev/setup/worker-failure): "Its machines can't be started on another worker, so you bring the worker back, and it starts its machines again."

virtax's makers also name this gap as one reason to pick [VMware vSphere](https://virtax.dev/blog/virtax-vs-vmware/#when-vmware-vsphere-is-the-better-fit) instead: "Fault Tolerance survives a host failure without dropping a connection". My build closes one part of it: when the server's Linux crashes, its machines and their connections go on, but for the cases in the table "After the crash" and in [the limits](#limits) below, on the same server and without a second one. It does not help when the power fails or the server never comes back. Fault Tolerance does, because it keeps a second copy of the machine in step on another host.

virtax can ["Move a running VM to another server; its IP addresses and open connections move with it."](https://virtax.dev/) That needs a Linux that works under the VM. My build keeps a running VM and its open connections when that Linux has crashed.

**This is no restore from a copy.** The same machine goes on from the crash itself, on the same server. When the whole server is lost, it does not help.

## How it works

<!-- picture slot: a strip in three dimensions of how it works, said to be a drawing -->

<img alt="A drawing in three dimensions of one server, in four frames. 1, before: two machines in memory that is set aside at boot, and the second Linux waiting beside them; a box names load, raise/arm/src/load.rs:342. 2, the panic: the rest of memory goes dark, and each processor saves what it holds of the machines; a box names virtax_crash_save, virtax/worker/kernel/c/crash.c:433. 3, kexec: a jump around the firmware into the second Linux, and the machines' memory does not move; a box says kexec, the server's own kernel file. 4, back: the machines are taken back in the same memory; a box names Network::carry, virtax/worker/network/src/network.rs:1897." src="docs/pictures/how-3d.webp" width="960">

*A drawing, not a recording: four frames of scene 4 of [the film](docs/FILM.md), rendered in Blender. Three boxes name a function of the build that I hand in, with its file and line, and one names kexec.*

<!-- made by tests/pictures/draw.py -->

<picture>
<source media="(max-width: 640px)" srcset="docs/pictures/how-narrow.svg">
<img alt="A drawing in three parts: before, the panic, after. A caller has one connection to the server through all three, with a pause at the panic. The server's Linux runs virtax while a second Linux waits, then it panics and jumps, then the second Linux runs virtax. One band of memory with the machines in it goes through all three." src="docs/pictures/how.svg">
</picture>

<!-- end of what draw.py made -->

*A drawing, not a recording: the server's Linux panics, the second Linux takes over, and the memory with the machines in it stays where it is.*

If a processor does not report that it stopped, no machine is brought back.

**Three more words on this page**

- **Second Linux:** the server's own kernel once more. It waits in memory set aside, and starts when the first one dies.
- **`raise`:** my tool. It loads the second Linux and says whether the server is protected.
- **`/keep`:** a file system in memory that a crash leaves alone.

**In kernel terms.** The guest's pages lie in RAM that `memmap=` keeps from the server's Linux, so they cross the `kexec` where they are, with the guest's TCP sockets and virtio rings in them. At the panic the other processors save their registers in the NMI that stops them. The one that panicked saves its own and copies into that RAM what KVM holds of each vCPU, such as the VMCB and the local APIC. The state of the devices was written there while the guest ran. The second kernel checks that each processor stopped, and a new monitor puts that state into new vCPUs over the same pages. While it rebuilds the way to the caller, it [lets no TCP reset out](raise/net/src/taps.rs#L454), so the caller's connection stays open. [The limits](docs/LIMITS.md#network-after-a-crash) have the cases in which one is lost all the same.

**No kernel patch.** The second Linux starts from the server's own kernel file in `/boot`. [virtax's module](virtax/worker/kernel), with my code in it, is out of tree and unsigned, as with virtax alone. It sets ten `ftrace` hooks, three in the crash path and seven in KVM ([`still.c`](virtax/worker/kernel/c/still.c), [`crash.c`](virtax/worker/kernel/c/crash.c)), and probes on the tracepoints `kvm_entry` and `kvm_exit`. It finds KVM's fields [by the kernel's BTF](raise/state/src/btf.rs). <!-- not a result: counted in the two files, held by tests/rounds/test_readme.py -->

[Code by step](docs/DESIGN.md#how-a-comeback-goes) | [What can stop it](docs/DESIGN.md#the-bad-moments)

## What was hard

What goes wrong when one Linux hands running machines to the next, why, and what I do: [ten rows, each with its test](docs/DESIGN.md#the-hard-parts). Five of the questions:

- [Do all processors stop, and how do you know?](docs/DESIGN.md#do-all-processors-stop-and-how-do-you-know)
- [What does a processor hold that memory does not?](docs/DESIGN.md#what-does-a-processor-hold-that-memory-does-not)
- [Is an exit that the monitor was working on done twice?](docs/DESIGN.md#is-an-exit-that-the-monitor-was-working-on-done-twice)
- [What does a card do that writes on?](docs/DESIGN.md#what-does-a-card-do-that-writes-on)
- [Why does the caller's TCP connection survive?](docs/DESIGN.md#why-does-the-callers-tcp-connection-survive)

## What is new

New here are the parts that carry a running virtax machine over a crash of its server's Linux: what virtax's kernel module writes down at the panic, the programs in [`raise/`](raise/) that check the dead Linux and let the machine go on over the same pages in the second one, the record of each device from which a new monitor goes on, and what virtax's storage server, network and worker hand on.

The idea is older than this project: Otherworld (2010) restarted a crashed kernel and ReHype (2011) a crashed hypervisor, each keeping what ran on it. [Earlier work](docs/DESIGN.md#earlier-work) says what each did and what I added for virtax. A US patent of Microsoft describes a recovery of this kind: ["In-place recovery of fatal system errors at virtualization hosts"](https://patents.google.com/patent/US12277040B2/en), US 12,277,040 B2, filed on 7 June 2023 and granted on 15 April 2025.

## Built on virtax

virtax's guest kernel and first program are unchanged. [My changes](docs/HOOKS.md#what-i-changed-in-it) span 311 virtax files, 123 of them new. <!-- not a result: counted with git diff --numstat against the import --> By lines that is 72,293 added and 1,564 taken away: 33,584 of the added ones are code and 38,709 are tests, by [the count of that page](docs/HOOKS.md#what-i-changed-in-it). Outside virtax, [`raise/`](raise/) has 89 Rust files with 31,880 lines and 26 shell scripts with 2,139, its tests among them. <!-- not a result: counted with git diff --numstat against the import, and with wc -l over raise/ --> Of virtax's own 5,270 Rust tests, 5,225 stand [unchanged](docs/TESTS.md#tests-i-kept-from-virtax). <!-- not a result: what tests/ci/theirs.py prints -->

- **Its kernel module** takes [a machine's pages](virtax/worker/kernel/c/page.c) from kept memory and writes down [each processor's state](virtax/worker/kernel/c/crash.c) at the panic.
- **Its monitor** keeps [a record](virtax/worker/vmm/src/keep/record.rs) of each device, and a [new one](virtax/worker/vmm/src/vm/mod.rs) goes on from it.
- **Its storage server** has [each write of the log](virtax/worker/storage/src/engine/store.rs) on the drive before its answer, where disks are kept, and its [open requests](virtax/worker/storage/src/vhost/inflight.rs) survive.
- **Its worker** [takes back](virtax/worker/bin/src/work/raised.rs) the machines that went on. It [checks whose memory a region holds](virtax/worker/bin/src/work.rs#L641) before it uses it. After ordinary restarts and then a crash, 3 of 3 rounds were right with it and [1 of 3 without](docs/MORE-TESTS.md#without-this-part-this-happens), on a virtual server with an older build. A capture after a restart was not tested. In virtax's own code the same reuse of names was [2966](#faults-i-found-in-virtax), up to v0.1.26. <!-- not a result: counted on its own page --> [`raise-net`](raise/net/src/taps.rs) calls virtax's own `tap` and `carry` for the network.

virtax's makers prove a release with [a script of their own](virtax/installer/try/hosts-proof), which crashes nothing. On GitHub's computers my build passed it as often as virtax alone on Intel, in 6 of 7 runs each, and less often on an AMD EPYC 9V74, in 1 of 10 against 3 of 9. On an EPYC 9V45 it was 4 of 4 against 3 of 4 ([every run](results/hosts-proof/README.md)). <!-- fact: hosts-proof-ours-passed-intel, hosts-proof-plain-passed-intel, hosts-proof-amd-ours-passed-9v74, hosts-proof-amd-plain-passed-9v74, hosts-proof-amd-ours-passed-9v45, hosts-proof-amd-plain-passed-9v45 -->

[What virtax gives in each, and what I built on it](docs/VIRTAX-CALLS.md#what-virtax-gives-and-what-i-add). Of [six proposed hooks](docs/HOOKS.md) I built [two](docs/hooks). The monitor's record [cannot become a hook](docs/HOOKS.md#what-cannot-become-a-hook) and would have to go into virtax.

## After the crash

| After the crash | |
| --- | --- |
| The machine's memory and its `boot_id` | The same. Its own program looks at 80 MiB of its memory every few seconds: [64 MiB](tests/hundred/machine.py#L11) whole, and the first and last 8 bytes of each page in 16 MiB that change all the time. That program does not look at the other pages, and they have [no checksum](#limits) <!-- not a result: settings of that program --> |
| Its open TCP connections | Go on, except when the server's table of them was [changing its size or damaged](docs/LIMITS.md#network-after-a-crash). When the second Linux does not bring the network back [within about 20 s after the server's drives are there](docs/LIMITS.md#the-second-linux-its-size-its-image-and-its-time-limits), those are lost in which the end that did not open them has to speak first. At an ingress node that takes its callers [on a VLAN](docs/LIMITS.md#network-after-a-crash) one can end too <!-- not a result: a limit in the program, and what the limits say --> |
| Its open disk writes | Survive, by a list in `/keep` ([each moment of a write](docs/ONE-WRITE.md#where-the-panic-falls), and which of them no test hits). Known faults can lose confirmed writes, and nothing says so. In one the cluster had missed [two changes of the disk's log](docs/LIMITS.md#disks-and-files-that-are-given-away-refused-or-lack-writes) before the crash. In another it had missed one, and then [agreed to a snapshot](docs/LIMITS.md#faults-of-virtax-v0119-in-this-tree) while the storage server was away. A capture that is accepted while that server starts again after the crash can [lack the last writes](docs/LIMITS.md#faults-of-virtax-v0119-in-this-tree) too. [Others](docs/LIMITS.md#power-cuts-the-pool-and-disks-that-are-unplugged) take a pool that fails, a lost server or a quick second plug |
| A machine in the middle of a move to another server | Did not go on in [3 of 6 such crashes](results/move-crash/README.md) on virtual servers with an earlier build: a person had to start it again from its disk. A seventh round has no result, because no crash came. [A later build](results/move-held/README.md) brings it back in more of the steps. With the one that I hand in I did not try it <!-- not a result: uncounted rounds, one for each step of a move --> |
| Its clock | Steps forward by the pause |
| The server until its restart | Lacks up to [612.5 MiB](results/rented-11/README.md#the-rounds), and [one processor](docs/LIMITS.md#the-server-after-a-comeback) if it crashed on another than its first. A drive takes 64 requests at a time in each queue, not 1,023 <!-- not a result: from the page of the trial, and from the limits --> |
| Connections of `vx run`, `vx ssh` and `vx host` | [End](docs/LIMITS.md#in-short-and-where-i-tested) |

## Limits

- **A second crash with no restart in between can be lost, on a real server.** Two of four runs of the earlier build lost the machines [there](results/rented-9/README.md). This build has a fix for one cause that I showed: [an interrupt that waited when Linux died, and that the next Linux took and never ended](results/left-interrupt/README.md). Two planted: 0 of 5 without the fix, 15 of 15 with it, on virtual servers whose SATA drive has its driver in a module. One alone did no harm. On the real server the fix was needed once, in [the trial](results/rented-11/README.md), and the machines went on. On the third server it was not needed in any crash. Whether such an interrupt cost the earlier build its row of a hundred [I do not know](results/rented-11/README.md#the-crash-with-the-stuck-interrupt). <!-- fact: left-interrupt-planted-went-on, left-interrupt-planted-without-went-on -->
- **The network card's driver can end the second Linux.** It did in 2 of 82 comebacks of earlier builds that started both ports of an Intel E800 card at once ([the fault](docs/LIMITS.md#a-fault-in-the-driver-ice)). This build starts them in turn. In its 145 crashes at the top that did not happen, and that proves nothing. <!-- not a result: a count over several folders, held by tests/rounds/test_claimed.py -->
- **So restart a server soon after a crash.** Without losing the machines: `vx machine hibernate`, restart as usual, `vx machine wake`. On virtual servers with one small machine each, [4 of 5 rounds](results/hibernate-restart-wake/README.md) were held: the machine kept its memory, and the next crash was held too. In the first one my own program stopped before that crash. Two of the four were with the earlier build. In those four new connections worked. Of the old ones, the one that asks went on in three and was reset in one, and the one that only listens heard nothing more in any. So callers may have to connect again. Not tried on a real server. <!-- not a result: uncounted rounds, their files are in that folder -->
- **A machine's own pages are not checked.** They have no checksum. If the dying kernel wrote into them, the machine goes on with that.
- **I triggered every crash myself.** On real servers with `echo c > /proc/sysrq-trigger`, the cleanest kind, but for 50 that died in five other ways, [25 with this build](results/rented-12/README.md) and [25 with the earlier one](results/rented-10/README.md). <!-- not a result: how the crashes were made -->
- **Nothing goes on after a fatal hardware error,** lost power or a hard reset: the machines start from their disks. But when nothing says what ended Linux, or it was an interrupt that Linux does not know (an NMI), [all goes on](docs/LIMITS.md#an-error-of-the-hardware), and `raise status` says to look at the hardware.
- **The caller waits.** In the trial, on the second server, callers waited 1.9 to 4.0 seconds: the one who asks 1,988 to 3,972 ms, the one who only listens 1,930 to 2,399 ms. A processor that hangs costs more, because Linux's watchdog needs about half a minute to see it: [in five hangs](results/rented-12/README.md#what-a-client-felt) the longest wait was 37.5 to 62.0 seconds. On the third server callers waited 7.8 to 14.7 seconds after the first crash of a round, and 2.4 to 3.7 after the second ([why](results/rented-13/README.md#why-the-first-silence-is-longer-here)). A client with a shorter time limit gives up before. <!-- not a result: the shortest and the longest of 20 crashes and of 5, counted on their own pages -->
- **A machine can run twice** just after `vx machine back --silent`, until its server hears from the cluster.
- **Only AMD, and three kernel builds** of Ubuntu 24.04. Secure Boot, encrypted machines, crash dump tools and AVIC have to be off. virtax's installer switches AVIC on, and mine switches it off, so [the price](docs/NUMBERS.md#avic-in-the-price) has that in it too. What it costs alone I have not measured. <!-- not a result: what raise status asks for -->
- **Not every machine is protected.** One that virtax starts by firmware is not, nor one with a disk that is a plain file of the server, and its record says why. A machine on arm64 is not either ([every case](docs/LIMITS.md#clocks-disks-consoles-and-network-cards-of-a-machine)). One that has shadow stacks switched on does not go on, and [nothing says so before a crash](docs/LIMITS.md#where-raise-status-says-yes-and-should-say-no). virtax's own kernel for machines is built without them.
- **The memory for kept machines has a fixed size,** set at the installation, which takes a restart. When it is full, a machine that needs one more page stands still, and [is shown as running](docs/LIMITS.md#what-to-know-first).
- **It is virtax v0.1.19,** with [known faults of it](docs/LIMITS.md#faults-of-virtax-v0119-in-this-tree). By 1 January 2027 eleven releases had come after it, v0.1.20 to v0.1.30, and most of their repairs are not here. **Why v0.1.19:** it was virtax's newest release when I took it in, on 23 December 2026 (v0.1.20 came on 24 December). My changes sit inside virtax's own files, [311 of them](docs/HOOKS.md#what-i-changed-in-it), so each newer release means carrying them over and running the crash series again. I spent the days on crashes instead, and reported what I found: nine of those reports are repaired in v0.1.21 to v0.1.27 ([all eleven](docs/FAULTS.md)).

**After a comeback, and on a larger server**

- **For some seconds the server is not protected.** The first yes of `raise status` came 16.1 to 17.5 s after a crash [in the trial](results/rented-11/README.md#the-rounds), 9.0 to 10.2 s [in the five other ways](results/rented-12/README.md), 20.4 to 25.2 s after a first crash [on the third server](results/rented-13/README.md#part-3-50-rounds-of-two-crashes) and 14.8 to 16.1 s after a second one there, and after a hang up to 32.9 s from when I heard of the panic. That one was [about 37 s after the panic, and about 66 s after the hang began](results/rented-12/held-back.txt). My tests ask other things first, so it may be earlier. [A second crash before that](docs/LIMITS.md#what-to-know-first) takes the machines. <!-- not a result: counted on their own pages -->
- **The fix for that interrupt can [come too late](docs/LIMITS.md#the-crash-and-the-second-linux)** where the driver of the server's drive is built into the kernel. A first form of it did, in the one try, with `virtio_blk`. This build was not tried there, and a built-in NVMe driver was not tried at all. Ubuntu has those of NVMe and SATA as modules.
- **On real servers I ran one to nine small machines at a time.** [Dozens](docs/LIMITS.md#in-short-and-where-i-tested) were not tried there. <!-- not a result: how the tests were made -->
- **A card can still write** where the dead Linux had told it to, until the second Linux takes the bus from it. [One that no IOMMU holds back](docs/LIMITS.md#cards-in-the-second-linux) can write to all memory.

Begin with [what to know first](docs/LIMITS.md#what-to-know-first). [Full limits](docs/LIMITS.md) include [when `raise status` wrongly says yes](docs/LIMITS.md#where-raise-status-says-yes-and-should-say-no).

## The price

**The price without a crash:** a synced write of 4096 bytes, one at a time, takes 1.8 times as long as with virtax alone, <!-- fact: rented-cost-1-write-bytes, rented-cost-1-write-ratio --> and 13,120 MiB of 32 GiB are set aside at boot: 8 GiB that the kept machines run in, 2 GiB for their records in `/keep`, and 2,880 MiB for the second Linux. That was measured with an older build, `59704e324c85`, not with the one that I hand in. With [a later one](results/rented-cost-2/README.md) it was 1.7 times. <!-- not a result: server settings in server.txt, and a rounded ratio that docs/NUMBERS.md has in full --> With [the build that I hand in](results/rented-14/README.md), on the third server, a synced write takes 1.521 times as long, and one time out of the machine and in again (`cpuid`) 1.06 times. <!-- fact: rented-14-write-ratio, rented-14-exit-ratio --> The larger number stands first, because [the plan](results/rented-14/before.md) says so. In a question and its answer, the start of a small program and counting no difference was seen. A database notices it: with 8 clients of `pgbench`, virtax alone gets 1.702 times as many transactions through as my build, and [1.72 times](results/rented-13/README.md#pgbench-beside-it) in a measurement before. With one client no difference was seen in either. <!-- fact: rented-14-pgbench-8-ratio, rented-13-pgbench-8-ratio --> The two do not promise the same: with mine a synced write is on the server's own drive before it is answered.

### On a day without a crash

With `59704e324c85` a synced write of 4096 bytes took 258 and 228 microseconds, against 130 with virtax alone. <!-- fact: rented-cost-1-write-bytes, rented-cost-1-write-before-us, rented-cost-1-write-after-us, rented-cost-1-write-makers-us --> The 1.8 is not made from these three rounded middles. It is 1.809, made from each machine's own times ([`number.py`](results/rented-cost-1/number.py)). <!-- fact: rented-cost-1-write-ratio --> Of 36,000 such writes 67 took over a millisecond, the longest 43 milliseconds. With virtax alone none of 18,000 did. <!-- fact: rented-cost-1-write-over-1-ms, rented-cost-1-write-longest-ms, rented-cost-1-write-makers-over-1-ms --> In [a later measurement](results/rented-cost-2/README.md) 3 of 36,000 did with virtax alone. <!-- fact: rented-cost-2-write-stock-over-1-ms --> The longest of them took 3.3 milliseconds. <!-- not a result: rounded from the table there --> [All costs](docs/NUMBERS.md#on-a-day-without-a-crash)

## Why not a standby copy?

[One on a second server](docs/MORE-TESTS.md#beside-the-other-ways-to-go-on) survives lost power and a server that never comes back, and my build does not. But with a copy as in Remus (2008) each answer waits until that server has caught up. A copy that holds nothing back loses some: with virtax's own points, one every 10 s, <!-- not a result: a setting of the test --> the caller's connection went on in [0 of 3 rounds](docs/MORE-TESTS.md#beside-the-other-ways-to-go-on) on virtual servers, and up to 505 answers were gone. <!-- fact: points-again-10s-list-connection-went-on, points-again-10s-list-answers-gone --> A third way is a point with a log of what came into the machine after it, which is played again at the takeover. I did not try that way, so I say nothing of what it loses or costs. My build needs no second server for the comeback, sends no memory away, and no answer waits for a copy. Its price is the one above. A copy that each answer waits for survives a crash of the server's Linux too, and more. Mine survives only that crash, and with one server. A database's own synchronous standby on a second server, as [PostgreSQL has one](https://www.postgresql.org/docs/current/warm-standby.html#SYNCHRONOUS-REPLICATION), keeps each confirmed write also when the first server never comes back, and my build does not. But it is for that one database alone, and at a takeover another process goes on and the clients have to connect again. My build keeps a [protected machine](docs/LIMITS.md#clocks-disks-consoles-and-network-cards-of-a-machine) running on one server, whatever program runs in it, with its memory and its open connections, but for the connections that the table "After the crash" names. A machine whose processor holds [a state that my build cannot carry over](docs/LIMITS.md#the-state-of-a-machines-processors), as shadow stacks that are switched on, does not go on. <!-- not a result: what the page behind the link says -->

## Faults I found in virtax

virtax's engineers confirmed all eleven. Ten I've seen, and only in tests. One I've only read in the code. On this one they wrote: ["Thank you for a precise report, with the cause. Confirmed with a test of our own: on main it read an older write in 6 to 25 of 160 places a run."](https://github.com/boxd-sh/virtax/issues/2024#issuecomment-8049487522) <!-- not a result: the words of virtax's makers -->

| Report | What went wrong | Repair in virtax |
| --- | --- | --- |
| [2024](https://github.com/boxd-sh/virtax/issues/2024) | When small writes to one disk wait for pool space, an older write can overwrite a newer confirmed one. | v0.1.21, [#2035](https://github.com/boxd-sh/virtax/pull/2035). I have [my own fix](virtax/worker/storage/src/engine/layer.rs#L1705). |

[All eleven, with their repairs](docs/FAULTS.md). Nine are repaired in virtax's releases, 2172 in part, and the eleventh was not yet on 1 January 2027. One of the nine is the tenth that I reported: ["After a server restart, a capture of one machine freezes and saves another machine's memory: region names start over and the worker keeps the old ones"](https://github.com/boxd-sh/virtax/issues/2966). It was repaired in [v0.1.27](https://github.com/boxd-sh/virtax/releases/tag/v0.1.27) of 30 December, the day after virtax's makers confirmed it, and [v0.1.28](https://github.com/boxd-sh/virtax/releases/tag/v0.1.28) closed a way that was left in v0.1.27. This tree has neither repair, and I did not test a capture after a restart with my build. I played the first nine that I reported again, 2172 among them, and [did not see eight again](results/reports-replayed/README.md), six on v0.1.25 and two on v0.1.26. With 2172 the connection is no longer reset, but a download still stops. The first seven were not played on v0.1.26, and none on v0.1.27 or a later one. <!-- not a result: uncounted runs, their files are in that folder -->

An eleventh I reported from reading virtax's code, and not from a test: on x86-64 a saved machine loses its shadow stack pointer ([3274](https://github.com/boxd-sh/virtax/issues/3274)). Another entry of this hackathon saw it happen in a machine and has a fix of its own, and my report names it. virtax's engineers [confirmed it](https://github.com/boxd-sh/virtax/issues/3274#issuecomment-8266893311) on 31 December 2026. The notes of [v0.1.30](https://github.com/boxd-sh/virtax/releases/tag/v0.1.30), of 1 January 2027, list it as known: "A fix is written and is being proven." This tree has it too ([more](docs/FAULTS.md#an-eleventh-found-by-reading)).

## The final test: the build that I hand in

The plans were public before their runs. A series that fails or is broken off keeps its row.

The new build was put to the setup in which the earlier one was lost. Then it died in the five other ways, by [a plan](results/rented-12/before.md) that was public before the first crash. In the two hangs that are not held, the machine that is asked and its connections went on by two of my three counting programs, and the loaded one by its one check. Each of the 25 was a first crash after a usual start, so they say nothing of the fix. Last it came onto a third server, from the public pages alone and with two gaps in them, and 50 of 50 rounds were held there, by [a plan](results/rented-13/before.md) that was public before anything on that server was changed. <!-- fact: rented-13-rounds-held --> Both gaps are closed. On the same hardware with a new system the pages were then followed [as written](results/rented-15/README.md), from the first command to the yes in 12 minutes and 3 seconds. <!-- not a result: the 723 s of the fact rented-15-install-s --> [All plans and outcomes](docs/EARLIER-BUILDS.md#the-build-right-before-the-one-that-i-hand-in)

## More tests

An older build, `de53afe1b208`, on another rented server, with a restart before each crash: the machine went on after [100 of 100](results/rented-4/README.md), and all 75,860 writes that it had confirmed when the panic showed on the server's console were on its disk. <!-- fact: rented-4-went-on-after-100, rented-4-confirmed-before-on-disk-metal-de53afe1-de53afe1 --> My [third count](results/rented-4/README.md#a-third-count-and-seven-rounds-that-it-does-not-decide) of the same rounds says so of 93 and leaves 7 undecided. <!-- not a result: second-count.txt, a count beside those two programs -->

**Two moments that no round had met before,** on GitHub's computers and with the build that I hand in. When the server crashed while a machine started its program for the first time, the machine went on and its program was started once, in [21 of 21 crashes](results/moments/README.md). <!-- fact: moments-start-once --> When it crashed again while the second Linux was bringing its machine back, no machine went on. In 22 of 22 it was started again from its disk. <!-- fact: moments-back-from-its-disk -->

**Kubernetes,** on virtual servers and with the older build `de53afe1b208`. A server crashed under a small Kubernetes in two of its machines. In [3 of 3 rounds](results/k3s/README.md) its open sessions went on, and it saw no change of a node or a pod. <!-- fact: k3s-went-on-ours, k3s-kubernetes-saw-nothing-ours --> With virtax alone it was 0 of 3. <!-- fact: k3s-went-on-plain, k3s-kubernetes-saw-nothing-plain --> A driver for volumes must not move anything when a server goes silent, because its machines may still run. Here they do run on.

**A side build, not the one that I hand in:** [`raise patch`](results/change/README.md) gives a virtual server another Linux while its machine runs on. The machine went on in 14 of 14 changes: 13 to the other Ubuntu kernel version, and one a fresh start of the same one. <!-- fact: change-again-went-on --> I tried it on virtual servers of one computer only, never on a real one. Its code is [one commit on a branch of its own](https://github.com/StephenSook/as-you-were/commit/1e70cd4f973304c25e3d9027a77208f792531929).

[A database's COMMIT, a cluster, a row of a hundred](docs/MORE-TESTS.md) | [A real server beside virtax alone](docs/EARLIER-BUILDS.md#on-a-real-server) | [All tests](docs/TESTS.md) | [All pictures](docs/pictures/README.md) | [Claims with their evidence](CLAIMS.md)

## History: the earlier builds

The rented server is the second one of the table at the top. The first row is an earlier form of the build that I hand in.

| Build | What was crashed | Held | Lost, or did not pass | Longest silence of a caller |
| --- | --- | --- | --- | --- |
| A first form of its repair | One try: a virtual server whose drive's driver is built into the kernel, with two waiting interrupts planted | - | [**Lost**](results/left-interrupt/README.md). The build that I hand in was not tried with such a driver | For good |
| The earlier build, [`4f9ad36f5f32`](https://github.com/StephenSook/as-you-were/commit/4f9ad36f5f3234b6e8500e0fad0476f4b300f45c) | That rented server, eight times in a row | [8 of 8](results/rented-8/README.md) | None | 3,392 ms <!-- fact: rented-8-row-held, rented-8-row-silent --> |
| The same | It died in five other ways | [24 of 25](results/rented-10/README.md) | 1 not held: my own test broke it off | 3,923 ms, and 40,528 ms with a hang <!-- not a result: counted on its own page --> |
| The same | 100 times in a row, under load | The first crash | [**Lost** at the second](results/rented-9/README.md) | 2.0 s at the first <!-- not a result: counted on its own page --> |
| The same | Two servers of a cluster at once | The machines of one server | [**Did not pass**](results/rented-cluster/README.md): those of the other were lost | 2.0 s on the one, for good on the other <!-- not a result: counted on its own page --> |
| The same | A virtual server, for 24 hours | 1,082 of 1,083 | [**Lost** after 12 h 41 min](https://github.com/StephenSook/as-you-were/blob/340fbf28f82296d096cf3edfad43b393eb2d9d64/results/again/beacon/day/README.md) | 7,527 ms at a held crash. Pauses of up to 21.5 s between two held ones, and 28.4 s after the lost one <!-- not a result: counted on its own page --> |
| The same | A virtual server, five times under virtax's own tests, played twice | The tests, [4,703 of 4,703](results/virtax-suite/README.md) both times | The first pair [**did not pass**](results/virtax-suite/README.md#the-test-that-failed-with-no-panic): one test failed in its run with no crash. In a second try both runs were the same | 3,517 ms <!-- not a result: counted on its own page --> |
| The same | A virtual server, while a language model answered | [Round 2](https://github.com/StephenSook/as-you-were/blob/0002b7961b0e07b51152268a827c807c5779d0b3/results/sentence/ROUND-2.md) | [**Did not pass** in round 1](https://github.com/StephenSook/as-you-were/blob/0002b7961b0e07b51152268a827c807c5779d0b3/results/sentence/README.md) | 6,849 ms in round 2. In round 1 4,882 ms, and 2,075 ms more after one piece <!-- not a result: two rounds, on their own pages --> |

The machines with virtax's own tests had 7 GiB of memory. <!-- not a result: settings of the tests, from their plans and programs -->

[Which build gave which number, and their crashes](docs/EARLIER-BUILDS.md). **Changed on 29 December 2026:** until then this page led with the 100 crashes of `de53afe1b208`, called that build the release, and named seven faults in virtax. The numbers of that build are the same. <!-- not a result: what the page said before -->

## How it was tested

[Plans, two counting programs, controls and planted faults](docs/MORE-TESTS.md#how-it-was-tested) | [Take one part out, and this happens](docs/MORE-TESTS.md#without-this-part-this-happens)

## Where things are

| Folder | What is in it |
| --- | --- |
| [`virtax/`](virtax/) | virtax v0.1.19 by boxd, with my changes in 311 of its files: [where it comes from](docs/VIRTAX-IMPORT.md), and [what I changed](docs/HOOKS.md#what-i-changed-in-it) <!-- not a result: counted with git diff --numstat against the import --> |
| [`raise/`](raise/) | My own programs for the way back, from the start of the second Linux to a machine that goes on: [each part](docs/RAISE-PARTS.md) |
| [`tests/`](tests/) | [The tests](tests/README.md): the programs that play a crash and count what came of it, and the checks of this repository |
| [`results/`](results/) | [The raw files of the rounds](results/README.md), which are most of the files here |
| [`docs/`](docs/) | The pages behind this one: [what to read next](docs/README.md) |
| [`models/`](models/) | Two TLA+ models of a takeover by another server, which is not part of this tree: [what they check](docs/MODELS.md) |
| [`site/`](site/) | [The website](https://stephensook.github.io/as-you-were/) and the live page |
| [`tools/`](tools/) | Git hooks that can stop a commit or a push with private text in it |

## Try it

```sh
git clone https://github.com/StephenSook/as-you-were.git && cd as-you-were && ./try
```

It needs x86-64 Linux with KVM, 9.4 GB of free memory and 11 GB of free disk. <!-- not a result: what ./try asks for, as docs/NUMBERS.md says --> It runs virtax alone first, then [the build that I hand in](https://github.com/StephenSook/as-you-were/releases/tag/build-969a6ec05115). That half needs an AMD processor. On Intel only the first one runs. [What it does](docs/NUMBERS.md#try-it) | [What should be the same in your run, and what will differ](docs/NUMBERS.md#what-should-be-the-same-in-your-run-and-what-will-differ) | [Install it on your server](docs/INSTALL.md)

**What a clone brings:** about 31,000 files and 550 MB. About 500 MB of that is `results/`, the raw files of the rounds. To read the code alone, [clone without `results/`](docs/README.md#a-clone-without-the-results): about 3,900 files and 50 MB. "Count its crashes again" below needs `results/`. <!-- not a result: counted with git ls-tree -r -l on 1 January 2027 -->

**Without such a computer:** fork this repository, enable **Actions**, choose [**try**](https://github.com/StephenSook/as-you-were/actions/workflows/try.yml) there, then **Run workflow**. GitHub's computers do the same test, but GitHub picks the processor, and my half runs there only on an AMD one that it was tried on. In my three runs from a fork with the form as it is, none got such a processor, and only virtax alone was played. To get my half, put `600` into `ask` and `[1,2,3,4,5]` into `computers`: five computers, five draws, and only my half is played ([more](docs/NUMBERS.md#try-it)). I have played that form on this repository and not from a fork. <!-- not a result: what the form asks for, and three runs that docs/NUMBERS.md lists --> With virtax alone it took [4.2 to 13.3 minutes](docs/NUMBERS.md#the-ten-jobs-on-computers-of-github) in ten jobs. <!-- fact: try-public-shortest, try-public-longest --> The half with my build comes on top. On 31 December both ran on this repository, [one round each](results/github-both-halves/README.md): 5:07 minutes with virtax alone, which lost everything, and 4:16 with the build that I hand in, which carried on. <!-- not a result: one round of each, no count, held by tests/rounds/test_judge.py --> In [a longer series](results/github-long/README.md) of that half the machine went on after 64 of 64 judged crashes. 54 more rounds have no verdict, among them all 46 on an AMD EPYC 7763. <!-- fact: github-long-went-on, github-long-no-verdict, github-long-7763-judged --> Now and then a run there ends without a result, which says nothing about virtax. Or it is red with virtax alone too, because a machine fell silent. [Why is not known](docs/LIMITS.md#what-try-does-and-does-not-show). [What it played so far](docs/NUMBERS.md#try-it)

### Count its crashes again

Without a server, count the crashes of the build that I hand in again, from their raw files, with Python 3.12. First the ten rounds of its trial, with one of my three counting programs. `python3 results/rented-11/counted.py` does that too and adds the words of the two others. This one takes about two seconds and ends with `HELD`: <!-- not a result: the time of one PC -->

```sh
python3 tests/hundred/rounds.py results/rented-11
```

Then its 25 crashes in five other ways. One of my three counting programs counts again, and the words of the two others are read from their files. 23 say `held`, and two say `not held`. <!-- not a result: what the command counts -->

```sh
python3 results/rented-12/counted.py
```

And the 50 rounds on the third server, with the same program as the first ones. It takes some seconds and ends with `HELD` too: <!-- not a result: what the command counts -->

```sh
python3 tests/hundred/rounds.py results/rented-13
```

**Or in a browser, with nothing installed:** [the count page](https://stephensook.github.io/as-you-were/count/) counts 100 crashes again in the page itself, from their raw files. They are crashes of two virtual servers with an earlier build, `56b716047fa7`, not of the build that I hand in. [The proof page](https://stephensook.github.io/as-you-were/evidence/) has every count and limit of this build, and [how it works](https://stephensook.github.io/as-you-were/how/) goes through one crash step by step. <!-- not a result: what the pages do -->

**The third counter**, [`tests/hundred-count/count.py`](tests/hundred-count/), was written without sight of the other two, and each round keeps its word in `third-count.txt`. It reads the files unpacked. It ends with `HELD through 2`: <!-- not a result: what the commands say -->

```sh
cp -r results/rented-11/round-9 /tmp/third && for f in /tmp/third/*.xz; do xz -dk "$f"; done
python3 tests/hundred-count/count.py /tmp/third
```

**Plant a mistake.** Copy round 9 of the trial, and take one line out of what the caller wrote down. The count of the round ends with `HELD`, that of the copy with `LOST`: <!-- not a result: what the commands say, held by tests/rounds/test_readme.py -->

```sh
cp -r results/rented-11/round-9 /tmp/planted
xzcat /tmp/planted/asks.txt.xz | sed 1000d > /tmp/planted/asks.txt
python3 tests/hundred/count.py results/rented-11/round-9
python3 tests/hundred/count.py /tmp/planted
```

`count.py` alone says `HELD` of a round without a crash too. So read its line `The servers panicked 2 times` as well. `rounds.py` asks for the crashes itself. <!-- not a result: what the commands say, held by tests/rounds/test_readme.py -->

[Those of the earlier builds too, and a third count](docs/NUMBERS.md#count-the-crashes-again)

## How I built it

During the hackathon, from 21 December 2026 on, with AI coding agents under my direction. The first commit of this repository is from 23 December. Changes had to pass tests, many written to fail first, and a second AI model reviewed the riskier ones. My work is what lies outside `virtax/`, and [my changes](docs/VIRTAX-IMPORT.md) in it. Not mine are virtax v0.1.19 by boxd in `virtax/`, three fonts, and lines of virtax that some files quote (`REUSE.toml`). [Licences](LICENSE)
