# Where the rounds ran

This page says of each folder here whether its server was a real one or a virtual one. [`README.md`](README.md) says what each folder shows.

| Where | Folders |
| --- | ---: |
| [A real server](#a-real-server) | 28 |
| [Virtual servers on GitHub's computers](#virtual-servers-on-githubs-computers) | 27 |
| [Virtual servers on test computers](#virtual-servers-on-test-computers) | 138 |
| [No server at all](#no-server-at-all) | 12 |
| [The files do not say](#the-files-do-not-say) | 9 |

A virtual server can show whether a machine and its open connections [survive a Linux panic](hundred/README.md).
It cannot show [what real drives and network cards do after their kernel dies](metal/README.md).

The tables follow the server under test. A virtual server counts even when the test left it running.
The last column gives exact text to find in each linked file.

## A real server

| Folder | Evidence | File | Find |
| --- | --- | --- | --- |
| [`metal`](metal/) | The tests crashed the kernels of two rented servers. | [README.md](metal/README.md) | `two rented servers` |
| [`rented-1`](rented-1/) | The rented server itself crashed three times. | [README.md](rented-1/README.md)<br>[meta.json](rented-1/r-1/judged/1-live/meta.json) | `crashes of a rented server`<br>`"rig":"metal"` |
| [`rented-2`](rented-2/) | The rented server crashed with two more machines on it. | [README.md](rented-2/README.md)<br>[meta.json](rented-2/b-1/judged/1-live/meta.json) | `crashes of the rented server`<br>`"rig":"metal"` |
| [`rented-3`](rented-3/) | The 100-round build ran through crashes of the rented server. | [README.md](rented-3/README.md)<br>[meta.json](rented-3/e-1/judged/1-live/meta.json) | `crashes of the rented server`<br>`"rig":"metal"` |
| [`rented-4`](rented-4/) | The 100-round build ran through 100 crashes of the rented server. | [README.md](rented-4/README.md)<br>[meta.json](rented-4/h-001/judged/1-live/meta.json) | `crashes of the rented server`<br>`"rig":"metal"` |
| [`rented-5`](rented-5/) | A later build ran through ten crashes of the rented server. | [README.md](rented-5/README.md)<br>[meta.json](rented-5/n-01/judged/1-live/meta.json) | `crashes of the same rented server`<br>`"rig":"metal"` |
| [`rented-6`](rented-6/) | The rented server crashed twice with no restart in between. | [README.md](rented-6/README.md) | `Two crashes of a rented server in a row` |
| [`rented-7`](rented-7/) | The rented server crashed six times in a row, and twice more in the control. | [README.md](rented-7/README.md) | `Six crashes of a rented server in a row` |
| [`rented-8`](rented-8/) | A second rented server crashed eight times in a row, and twice more in the control. | [README.md](rented-8/README.md) | `Eight crashes of a second rented server in a row` |
| [`rented-9`](rented-9/) | A row of 100 crashes of the same server under load, which was lost at its second crash. | [README.md](rented-9/README.md)<br>[console-A.txt](rented-9/cause/1/console-A.txt) | `A row of 100 crashes of a real server was lost at its second crash`<br>`Hardware name: Supermicro AS -3015MR-H10TNR` |
| [`rented-9-trials`](rented-9-trials/) | Trials after that row: what was seen of its cause, and six rounds with a repaired build. | [README.md](rented-9-trials/README.md) | `Trials after the loss of the row of 100: one cause that was seen once, and a repair that these rounds do not show` |
| [`rented-10`](rented-10/) | 25 crashes of the same server that die in five other ways than the usual ordered one. | [README.md](rented-10/README.md) | `25 crashes of a real server that died in five other ways: 24 held, 1 not` |
| [`rented-11`](rented-11/) | Ten rounds of two crashes of the same server with the repaired build. | [README.md](rented-11/README.md)<br>[console-A.txt](rented-11/round-1/console-A.txt) | `10 rounds of two crashes of a real server with the repaired build: all held`<br>`Hardware name: Supermicro AS -3015MR-H10TNR` |
| [`rented-12`](rented-12/) | The same five ways and 25 crashes with the build that is handed in. | [README.md](rented-12/README.md)<br>[console-A.txt](rented-12/irq-1/console-A.txt) | `25 crashes of a real server in five other ways, with the build that is handed in: 23 held, 2 not`<br>`Hardware name: Supermicro AS -3015MR-H10TNR` |
| [`film-take`](film-take/) | One shot for the film: a transaction that was open while its server crashed. | [README.md](film-take/README.md) | `One shot of the film: a transaction that was open while its server crashed` |
| [`rented-13`](rented-13/) | The build on a third rented server: the installation, 50 rounds of two crashes, and the same crash with and without the keeping. | [README.md](rented-13/README.md)<br>[console-A.txt](rented-13/round-1/console-A.txt) | `A third rented server: 50 of 50 rounds of two crashes held`<br>`Hardware name: Supermicro AS -3015MR-H8TNR` |
| [`rented-14`](rented-14/) | What the build costs beside virtax alone, on the third rented server. | [README.md](rented-14/README.md) | `on the third rented server` |
| [`rented-15`](rented-15/) | The third rented server crashed ten times, after its system was new and the public pages alone had set it up. | [README.md](rented-15/README.md)<br>[console-A.txt](rented-15/round-1/console-A.txt) | `It is the same server as in`<br>`Hardware name: Supermicro AS -3015MR-H8TNR` |
| [`live-1`](live-1/) | The third rented server crashed once, as a trial before the first crash of the plan. No crash of the plan is here yet. | [changes.txt](live-1/changes.txt)<br>[rounds.txt](live-1/trial/rounds.txt) | `One round is played as a trial before the first crash of the plan`<br>`panic 22:00:05.366 on processor 5 of 16` |
| [`rented-cluster`](rented-cluster/) | The plan names two rented servers, and they crashed at once. | [plan.txt](rented-cluster/plan.txt)<br>[meta.json](rented-cluster/real-1/1-live/meta.json) | `two rented servers of one cluster`<br>`"rig":"metal"` |
| [`rented-cluster-practices`](rented-cluster-practices/) | The practice rounds ran on the same rented servers. | [README.md](rented-cluster-practices/README.md) | `same rented servers` |
| [`rented-commit-1`](rented-commit-1/) | The rented server's Linux panicked during a database session. | [README.md](rented-commit-1/README.md) | `on the rented server` |
| [`rented-controls-1`](rented-controls-1/) | The controls crashed the same rented server. | [README.md](rented-controls-1/README.md)<br>[meta.json](rented-controls-1/c-makers/judged/1-live/meta.json) | `same rented server`<br>`"rig":"metal"` |
| [`rented-controls-2`](rented-controls-2/) | The controls crashed the same rented server. | [README.md](rented-controls-2/README.md)<br>[meta.json](rented-controls-2/d-makers-1/judged/1-live/meta.json) | `same rented server`<br>`"rig":"metal"` |
| [`rented-cost-1`](rented-cost-1/) | The measurements used the same server as the rented crash tests. | [before.md](rented-cost-1/before.md)<br>[README.md](rented-cost-1/README.md) | `server-a`<br>`Nothing crashes here` |
| [`rented-cost-2`](rented-cost-2/) | The measurements used the same server as the 100 crashes. | [before.md](rented-cost-2/before.md)<br>[README.md](rented-cost-2/README.md) | `the server of `<br>`Nothing crashes here` |
| [`rented-traps-1`](rented-traps-1/) | Eight machines shared the rented server through four crashes. | [README.md](rented-traps-1/README.md) | `crashes of the rented server` |
| [`rented-traps-2`](rented-traps-2/) | The rented server crashed with eight machines on the 100-round build. | [README.md](rented-traps-2/README.md) | `crash of the rented server` |

## Virtual servers on GitHub's computers

| Folder | Evidence | File | Find |
| --- | --- | --- | --- |
| [`first-answer`](first-answer/) | Each start used a fresh virtual server on GitHub. | [README.md](first-answer/README.md) | `GitHub's public computers` |
| [`github-daily-silent-later`](github-daily-silent-later/) | The runner saved the report and Linux identified QEMU. | [report.txt](github-daily-silent-later/round/report.txt)<br>[console-1.txt](github-daily-silent-later/round/console-1.txt) | `/home/runner/`<br>`Hardware name: QEMU` |
| [`github-daily-silent-before`](github-daily-silent-before/) | The runner kept the log and Linux found that it runs under KVM. | [try.log](github-daily-silent-before/try.log)<br>[console-1.txt](github-daily-silent-before/round/console-1.txt) | `/home/runner/`<br>`Hypervisor detected: KVM` |
| [`github-daily-silent-a-while`](github-daily-silent-a-while/) | The runner saved the report and Linux identified QEMU. | [report.txt](github-daily-silent-a-while/round/report.txt)<br>[console-1.txt](github-daily-silent-a-while/round/console-1.txt) | `/home/runner/`<br>`Hardware name: QEMU` |
| [`github-ours`](github-ours/) | The GitHub job's crash log identifies QEMU. | [README.md](github-ours/README.md)<br>[console-1.txt](github-ours/job-1/console-1.txt) | `GitHub's public computers`<br>`QEMU` |
| [`github-long`](github-long/) | Each round ran on a public computer of GitHub, and the crash log of one identifies QEMU. | [README.md](github-long/README.md)<br>[console-1.txt](github-long/try-25/ours-20261231T035343Z/console-1.txt) | `public computers`<br>`Hardware name: QEMU` |
| [`github-both-halves`](github-both-halves/) | The run's page names GitHub, and the console identifies QEMU. | [README.md](github-both-halves/README.md)<br>[console-1.txt](github-both-halves/ours/console-1.txt) | `public computer of GitHub`<br>`QEMU` |
| [`github-plain-0.1.21`](github-plain-0.1.21/) | The GitHub control's console identifies QEMU. | [README.md](github-plain-0.1.21/README.md)<br>[console-1.txt](github-plain-0.1.21/job-2/console-1.txt) | `public computers of GitHub`<br>`QEMU` |
| [`github-plain-0.1.24`](github-plain-0.1.24/) | The GitHub control's console identifies QEMU. | [README.md](github-plain-0.1.24/README.md)<br>[console-1.txt](github-plain-0.1.24/job-2/console-1.txt) | `public computers of GitHub`<br>`QEMU` |
| [`github-plain-0.1.29`](github-plain-0.1.29/) | The GitHub control's console identifies QEMU. | [README.md](github-plain-0.1.29/README.md)<br>[console-1.txt](github-plain-0.1.29/job-2/console-1.txt) | `public computers of GitHub`<br>`QEMU` |
| [`github-plain-0.1.30`](github-plain-0.1.30/) | The GitHub control's console identifies QEMU. | [README.md](github-plain-0.1.30/README.md)<br>[console-1.txt](github-plain-0.1.30/job-2/console-1.txt) | `public computers of GitHub`<br>`QEMU` |
| [`hosts-proof`](hosts-proof/) | Each run was on a public computer of GitHub, and the server's Linux found QEMU. Nothing crashed. | [README.md](hosts-proof/README.md)<br>[server.txt](hosts-proof/4/plain/server.txt) | `GitHub's public computers`<br>`QEMU Standard PC` |
| [`moments`](moments/) | Each round ran on a public computer of GitHub, on a virtual server in it. | [README.md](moments/README.md) | `public computers` |
| [`nested-answers`](nested-answers/) | A virtual server ran inside a GitHub virtual computer. | [README.md](nested-answers/README.md) | `GitHub's public computers` |
| [`silent`](silent/) | The packet trace comes from job 10 of the GitHub series. | [README.md](silent/README.md)<br>[docs/NUMBERS.md](../docs/NUMBERS.md) | `ten-github-2.txt`<br>`Ten jobs on computers of GitHub` |
| [`silent-before`](silent-before/) | The virtual server fell silent inside a GitHub job. | [README.md](silent-before/README.md) | `GitHub's public computers` |
| [`try-github-1`](try-github-1/) | The runner saved the report and Linux identified QEMU. | [report.txt](try-github-1/report.txt)<br>[console-1.txt](try-github-1/console-1.txt) | `/home/runner/`<br>`Hardware name: QEMU` |
| [`try-github-10`](try-github-10/) | The runner saved the report and Linux identified QEMU. | [report.txt](try-github-10/report.txt)<br>[console-1.txt](try-github-10/console-1.txt) | `/home/runner/`<br>`Hardware name: QEMU` |
| [`try-github-11`](try-github-11/) | The runner saved the report and Linux identified QEMU. | [report.txt](try-github-11/report.txt)<br>[console-1.txt](try-github-11/console-1.txt) | `/home/runner/`<br>`Hardware name: QEMU` |
| [`try-github-2`](try-github-2/) | The runner saved the report and Linux identified QEMU. | [report.txt](try-github-2/report.txt)<br>[console-1.txt](try-github-2/console-1.txt) | `/home/runner/`<br>`Hardware name: QEMU` |
| [`try-github-3`](try-github-3/) | The runner saved the report and Linux identified QEMU. | [report.txt](try-github-3/report.txt)<br>[console-1.txt](try-github-3/console-1.txt) | `/home/runner/`<br>`Hardware name: QEMU` |
| [`try-github-4`](try-github-4/) | The runner saved the report and Linux identified QEMU. | [report.txt](try-github-4/report.txt)<br>[console-1.txt](try-github-4/console-1.txt) | `/home/runner/`<br>`Hardware name: QEMU` |
| [`try-github-5`](try-github-5/) | The runner saved the report and Linux identified QEMU. | [report.txt](try-github-5/report.txt)<br>[console-1.txt](try-github-5/console-1.txt) | `/home/runner/`<br>`Hardware name: QEMU` |
| [`try-github-6`](try-github-6/) | The runner saved the report and Linux identified QEMU. | [report.txt](try-github-6/report.txt)<br>[console-1.txt](try-github-6/console-1.txt) | `/home/runner/`<br>`Hardware name: QEMU` |
| [`try-github-7`](try-github-7/) | The runner saved the report and Linux identified QEMU. | [report.txt](try-github-7/report.txt)<br>[console-1.txt](try-github-7/console-1.txt) | `/home/runner/`<br>`Hardware name: QEMU` |
| [`try-github-8`](try-github-8/) | The runner saved the report and Linux identified QEMU. | [report.txt](try-github-8/report.txt)<br>[console-1.txt](try-github-8/console-1.txt) | `/home/runner/`<br>`Hardware name: QEMU` |
| [`try-github-9`](try-github-9/) | The runner saved the report and Linux identified QEMU. | [report.txt](try-github-9/report.txt)<br>[console-1.txt](try-github-9/console-1.txt) | `/home/runner/`<br>`Hardware name: QEMU` |

## Virtual servers on test computers

Linux ran in QEMU there, and that Linux crashed. The computers under it had an AMD EPYC 4345P or an EPYC 4245P in most of these. In four it was a machine of boxd, which is itself virtual.

| Folder | Evidence | File | Find |
| --- | --- | --- | --- |
| [`again`](again/) | One virtual server crashed ten times with no restart. | [README.md](again/README.md) | `One virtual server` |
| [`away`](away/) | Both ends of the move shared one computer. | [README.md](away/README.md) | `virtual servers on one computer` |
| [`away-crash`](away-crash/) | One computer hosted both servers during the download. | [README.md](away-crash/README.md) | `virtual servers of one computer` |
| [`bench-paired`](bench-paired/) | The paired runs used QEMU on an EPYC 4345P. | [meta.json](bench-paired/meta.json) | `"rig":"qemu"` |
| [`bench-plain`](bench-plain/) | The speed test used QEMU on an EPYC 4345P. | [meta.json](bench-plain/meta.json) | `"rig":"qemu"` |
| [`boot`](boot/) | QEMU ran Ubuntu on an EPYC 4345P. | [README.md](boot/README.md) | `QEMU 8.2.2` |
| [`broken-pages`](broken-pages/) | QEMU reported the errors to one server of a virtual cluster. | [README.md](broken-pages/README.md) | `three virtual servers` |
| [`callers-pauses`](callers-pauses/) | QEMU ran the server of each row. | [README.md](callers-pauses/README.md) | `virtual servers, 969a6ec05115` |
| [`card-taken-away`](card-taken-away/) | The card belonged to a virtual server on an EPYC 4345P. | [README.md](card-taken-away/README.md) | `virtual server` |
| [`change`](change/) | A virtual server was told to go over to another Linux. | [README.md](change/README.md) | `was told to a virtual server` |
| [`cluster-ours`](cluster-ours/) | The cluster ran in QEMU on an EPYC 4245P. | [meta.json](cluster-ours/1/1-live/meta.json) | `"rig":"qemu"` |
| [`cluster-ours-22907e04d`](cluster-ours-22907e04d/) | The crash log puts server 62 in QEMU. | [1.log](cluster-ours-22907e04d/1.log) | `planted crash on server 62, qemu` |
| [`cluster-ours-one-normal`](cluster-ours-one-normal/) | The crash log puts server 61 in QEMU. | [1.log](cluster-ours-one-normal/1.log) | `planted crash on server 61, qemu` |
| [`cluster-plain-old`](cluster-plain-old/) | The control ran in QEMU on an EPYC 4245P. | [meta.json](cluster-plain-old/1/1-live/meta.json) | `"rig":"qemu"` |
| [`cluster-plain-young`](cluster-plain-young/) | The index puts the young machines on three virtual servers. | [summary.txt](cluster-plain-young/summary.txt)<br>[results/README.md](README.md) | `came back by reset`<br>`Three virtual servers` |
| [`cluster-plain-young-written`](cluster-plain-young-written/) | The index puts the early writes on three virtual servers. | [summary.txt](cluster-plain-young-written/summary.txt)<br>[results/README.md](README.md) | `came back by reset`<br>`Three virtual servers` |
| [`cold-starts`](cold-starts/) | QEMU started the server on an EPYC 4345P. | [README.md](cold-starts/README.md) | `QEMU 8.2.2` |
| [`commit`](commit/) | Both series ran on virtual servers of one computer. | [PLAN.md](commit/PLAN.md) | `Both run on virtual servers on one computer` |
| [`crash-1`](crash-1/) | Linux reports a QEMU PC on an EPYC 4345P. | [console.txt](crash-1/1-quiet-1/console.txt) | `Hardware name: QEMU` |
| [`crash-busy-1`](crash-busy-1/) | Linux reports a QEMU PC on an EPYC 4345P. | [console.txt](crash-busy-1/2-busy-1/console.txt) | `Hardware name: QEMU` |
| [`crash-card-1`](crash-card-1/) | Linux reports a QEMU PC on an EPYC 4345P. | [console.txt](crash-card-1/1-busy-kvmclock-1/console.txt) | `Hardware name: QEMU` |
| [`crash-controls-1`](crash-controls-1/) | Linux reports a QEMU PC on an EPYC 4345P. | [console.txt](crash-controls-1/2-busy-1/console.txt) | `Hardware name: QEMU` |
| [`dead-timer`](dead-timer/) | QEMU ran each server, and its firmware's table planted the fault. | [qemu-dead](dead-timer/qemu-dead) | `qemu-system-x86_64` |
| [`disk-control-answer-once`](disk-control-answer-once/) | The disk server ran in QEMU on an EPYC 4345P. | [1-frozen/1](disk-control-answer-once/1-frozen/1)<br>[meta](disk-control-answer-once/meta) | `Hardware name: QEMU`<br>`EPYC 4345P` |
| [`disk-control-cached-writes`](disk-control-cached-writes/) | The disk server ran in QEMU on an EPYC 4345P. | [1-written/1](disk-control-cached-writes/1-written/1)<br>[meta](disk-control-cached-writes/meta) | `Hardware name: QEMU`<br>`EPYC 4345P` |
| [`disk-control-pool-made-anew`](disk-control-pool-made-anew/) | The disk server ran in QEMU on an EPYC 4345P. | [1-no-pool/1](disk-control-pool-made-anew/1-no-pool/1)<br>[meta](disk-control-pool-made-anew/meta) | `Hardware name: QEMU`<br>`EPYC 4345P` |
| [`disk-control-unmarked`](disk-control-unmarked/) | The disk server ran in QEMU on an EPYC 4345P. | [1-short-log/1](disk-control-unmarked/1-short-log/1)<br>[meta](disk-control-unmarked/meta) | `Hardware name: QEMU`<br>`EPYC 4345P` |
| [`disk-control-unprotected-cached`](disk-control-unprotected-cached/) | The disk server ran in QEMU on an EPYC 4345P. | [1-refused-kept/1](disk-control-unprotected-cached/1-refused-kept/1)<br>[meta](disk-control-unprotected-cached/meta) | `Hardware name: QEMU`<br>`EPYC 4345P` |
| [`disk-control-unsynced-recovery`](disk-control-unsynced-recovery/) | The disk server ran in QEMU on an EPYC 4345P. | [1-unsynced/1](disk-control-unsynced-recovery/1-unsynced/1)<br>[meta](disk-control-unsynced-recovery/meta) | `Hardware name: QEMU`<br>`EPYC 4345P` |
| [`disk-control-word-not-kept`](disk-control-word-not-kept/) | The disk server ran in QEMU on an EPYC 4345P. | [1-elsewhere/1](disk-control-word-not-kept/1-elsewhere/1)<br>[meta](disk-control-word-not-kept/meta) | `Hardware name: QEMU`<br>`EPYC 4345P` |
| [`disk-forgets`](disk-forgets/) | The drive probe stopped QEMU on an EPYC 4345P. | [drives/1-forget-probe/1](disk-forgets/drives/1-forget-probe/1)<br>[meta](disk-forgets/drives/meta) | `qemu-system-x86_64`<br>`EPYC 4345P` |
| [`disk-forgets-2`](disk-forgets-2/) | The drive probe stopped QEMU on an EPYC 4345P. | [drives/1-forget-probe/1](disk-forgets-2/drives/1-forget-probe/1)<br>[meta](disk-forgets-2/drives/meta) | `qemu-system-x86_64`<br>`EPYC 4345P` |
| [`disk-kept`](disk-kept/) | The disk server ran in QEMU on an EPYC 4345P. | [1-written/1](disk-kept/1-written/1)<br>[meta](disk-kept/meta) | `Hardware name: QEMU`<br>`EPYC 4345P` |
| [`disk-kept-59704e324`](disk-kept-59704e324/) | The disk tests used virtual servers on an EPYC 4345P. | [README.md](disk-kept-59704e324/README.md) | `virtual servers` |
| [`disk-list-thrown-away`](disk-list-thrown-away/) | The disk server ran in QEMU on an EPYC 4345P. | [1-storm-used-index/1](disk-list-thrown-away/1-storm-used-index/1)<br>[meta](disk-list-thrown-away/meta) | `Hardware name: QEMU`<br>`EPYC 4345P` |
| [`disk-list-thrown-away-2`](disk-list-thrown-away-2/) | The disk server ran in QEMU on an EPYC 4345P. | [1-storm-used-index/1](disk-list-thrown-away-2/1-storm-used-index/1)<br>[meta](disk-list-thrown-away-2/meta) | `Hardware name: QEMU`<br>`EPYC 4345P` |
| [`disk-power`](disk-power/) | The power cut stopped QEMU on an EPYC 4345P. | [not-kept-1-to-3/1-cut-5-10000-plain/1](disk-power/not-kept-1-to-3/1-cut-5-10000-plain/1)<br>[meta](disk-power/not-kept-1-to-3/meta) | `qemu-system-x86_64`<br>`EPYC 4345P` |
| [`disk-refused`](disk-refused/) | The disk server ran in QEMU on an EPYC 4345P. | [1-short-log/1](disk-refused/1-short-log/1)<br>[meta](disk-refused/meta) | `Hardware name: QEMU`<br>`EPYC 4345P` |
| [`disk-refused-kept`](disk-refused-kept/) | The disk server ran in QEMU on an EPYC 4345P. | [1-refused-kept/1](disk-refused-kept/1-refused-kept/1)<br>[meta](disk-refused-kept/meta) | `Hardware name: QEMU`<br>`EPYC 4345P` |
| [`disk-replugged`](disk-replugged/) | One shared computer hosted the virtual workers and disk pool. | [README.md](disk-replugged/README.md) | `one shared computer` |
| [`disk-short-count`](disk-short-count/) | QEMU hosted the short log test on an EPYC 4345P. | [README.md](disk-short-count/README.md) | `QEMU 8.2.2` |
| [`dozens`](dozens/) | One virtual server held 32 machines. | [README.md](dozens/README.md) | `The server is a virtual one` |
| [`elsewhere`](elsewhere/) | A machine was given away from a crashed virtual server. | [README.md](elsewhere/README.md) | `Real servers: these are virtual ones` |
| [`exchange-gap`](exchange-gap/) | QEMU ran the kernel exchange on an EPYC 4345P. | [README.md](exchange-gap/README.md) | `QEMU 8.2.2` |
| [`first-crash`](first-crash/) | The test tracked QEMU memory across virtual crashes. | [README.md](first-crash/README.md) | `QEMU` |
| [`full-disk-59704e324`](full-disk-59704e324/) | The disk test reused the virtual server from the stop tests. | [README.md](full-disk-59704e324/README.md) | `same virtual server` |
| [`full-kept-disk`](full-kept-disk/) | The full disk crash ran in QEMU on an EPYC 4345P. | [README.md](full-kept-disk/README.md) | `QEMU 8.2.2` |
| [`full-region`](full-region/) | QEMU hosted the memory test on an EPYC 4345P. | [README.md](full-region/README.md) | `QEMU 8.2.2` |
| [`full-region-59704e324`](full-region-59704e324/) | A virtual server on an EPYC 4345P ran the memory test. | [README.md](full-region-59704e324/README.md) | `virtual server` |
| [`hardware-refusal`](hardware-refusal/) | QEMU reported the fault to one server of a virtual cluster. | [README.md](hardware-refusal/README.md) | `rounds on virtual servers` |
| [`hibernate-restart-wake`](hibernate-restart-wake/) | QEMU ran each server, and it was restarted between two crashes. | [README.md](hibernate-restart-wake/README.md) | `These are virtual servers` |
| [`hooks`](hooks/) | QEMU hosted the kernel hooks on an EPYC 4345P. | [README.md](hooks/README.md) | `QEMU 8.2.2` |
| [`hundred`](hundred/) | The two virtual servers shared one computer. | [README.md](hundred/README.md) | `two virtual servers` |
| [`idle`](idle/) | QEMU ran the idle servers on an EPYC 4345P. | [README.md](idle/README.md) | `QEMU 8.2.2` |
| [`images`](images/) | One virtual server held the six images. | [README.md](images/README.md) | `on a virtual server` |
| [`k3s`](k3s/) | The Kubernetes round ran in QEMU on an EPYC 4345P. | [meta.json](k3s/1-ours/1-live/meta.json) | `"rig":"qemu"` |
| [`kept-disk-refused`](kept-disk-refused/) | QEMU hosted the damaged disk on an EPYC 4345P. | [README.md](kept-disk-refused/README.md) | `QEMU 8.2.2` |
| [`kernels`](kernels/) | QEMU ran the server with the other kernel on an EPYC 4345P. | [meta.json](kernels/installed-44-1/judged/1-panic/meta.json) | `"rig":"qemu"` |
| [`lab-plain-0.1.26`](lab-plain-0.1.26/) | QEMU ran the server of the one round. | [README.md](lab-plain-0.1.26/README.md) | `in QEMU on a test computer` |
| [`late-monitor`](late-monitor/) | The delayed monitor ran in QEMU on an EPYC 4345P. | [meta.json](late-monitor/new/judged/3111-live/meta.json) | `"rig":"qemu"` |
| [`last-words`](last-words/) | QEMU ran the server whose Linux crashed. | [said.txt](last-words/said.txt) | `Hardware name: QEMU Standard PC` |
| [`late-stop`](late-stop/) | The crash console shows QEMU and an EPYC 4345P. | [console.txt](late-stop/after/2-busy-late-1/console.txt) | `QEMU` |
| [`left`](left/) | One virtual test server hosted the machines at an unnamed site. | [README.md](left/README.md) | `virtual test server` |
| [`left-interrupt`](left-interrupt/) | QEMU ran each server, and a module of mine planted the fault. The file in `lab-3/` is from a real server. | [qemu-sata](left-interrupt/qemu-sata) | `qemu-system-x86_64` |
| [`machine-check`](machine-check/) | QEMU reported the fault to one of three virtual servers. | [README.md](machine-check/README.md) | `QEMU` |
| [`machines-refused`](machines-refused/) | QEMU ran the two plays on an EPYC 4345P. | [README.md](machines-refused/README.md) | `QEMU 8.2.2` |
| [`missed-freeze`](missed-freeze/) | One computer hosted the virtual servers of each round. | [README.md](missed-freeze/README.md) | `on virtual servers` |
| [`module`](module/) | The lab ran a virtual server inside a virtual computer. | [asked.txt](module/asked.txt) | `virtual server on a virtual computer` |
| [`monitor-killed`](monitor-killed/) | QEMU ran one virtual server on an EPYC 4345P. | [README.md](monitor-killed/README.md) | `one virtual server` |
| [`installer-halves`](installer-halves/) | QEMU ran a new virtual server of 8192 MiB for each run, on an EPYC 4345P. | [README.md](installer-halves/README.md) | `new virtual server of 8192 MiB` |
| [`move-crash`](move-crash/) | One computer hosted four virtual servers during the moves. | [README.md](move-crash/README.md) | `four virtual servers` |
| [`move-held`](move-held/) | One computer hosted the four virtual servers of each round. | [README.md](move-held/README.md) | `on virtual servers` |
| [`net`](net/) | The rounds on the network used virtual servers in QEMU. | [README.md](net/README.md) | `on virtual servers with Ubuntu 24.04` |
| [`new-worker`](new-worker/) | QEMU hosted the restarted worker on an EPYC 4345P. | [meta.json](new-worker/w7-worker-2/judged/1-live/meta.json) | `"rig":"qemu"` |
| [`node-line`](node-line/) | Three virtual servers ran on one computer. | [README.md](node-line/README.md) | `Three virtual servers` |
| [`nudge`](nudge/) | The crashed server and its caller were both virtual. | [README.md](nudge/README.md) | `two virtual servers on one test computer` |
| [`one-of-three`](one-of-three/) | The cluster used QEMU on an EPYC 4245P. | [meta.json](one-of-three/ours/1/1-live/meta.json) | `"rig":"qemu"` |
| [`outbound-reset`](outbound-reset/) | Each cluster used virtual servers on one computer. | [README.md](outbound-reset/README.md) | `virtual servers on one computer` |
| [`panic-in-capture`](panic-in-capture/) | QEMU ran the server of each round. | [README.md](panic-in-capture/README.md) | `virtual servers, 969a6ec05115` |
| [`place`](place/) | QEMU tried two board types on an EPYC 4345P. | [README.md](place/README.md) | `QEMU 8.2.2` |
| [`plain-0.1.19-1`](plain-0.1.19-1/) | The console identifies a QEMU PC on an EPYC 4345P. | [console-1.txt](plain-0.1.19-1/console-1.txt) | `Hardware name: QEMU` |
| [`plain-0.1.19-2`](plain-0.1.19-2/) | The console identifies a QEMU PC on an EPYC 4345P. | [console-1.txt](plain-0.1.19-2/console-1.txt) | `Hardware name: QEMU` |
| [`plain-0.1.19-3`](plain-0.1.19-3/) | The console identifies a QEMU PC on an EPYC 4345P. | [console-1.txt](plain-0.1.19-3/console-1.txt) | `Hardware name: QEMU` |
| [`plain-0.1.19-calm`](plain-0.1.19-calm/) | The index places this EPYC control on one virtual server. | [meta.json](plain-0.1.19-calm/meta.json)<br>[results/README.md](README.md) | `EPYC 4345P`<br>`on one virtual server` |
| [`plain-1`](plain-1/) | The console identifies a QEMU PC on an EPYC 4345P. | [console-1.txt](plain-1/console-1.txt) | `Hardware name: QEMU` |
| [`plain-2`](plain-2/) | The console identifies a QEMU PC on an EPYC 4345P. | [console-1.txt](plain-2/console-1.txt) | `Hardware name: QEMU` |
| [`plain-3`](plain-3/) | The console identifies a QEMU PC on an EPYC 4345P. | [console-1.txt](plain-3/console-1.txt) | `Hardware name: QEMU` |
| [`plain-calm`](plain-calm/) | The index places this EPYC control on one virtual server. | [meta.json](plain-calm/meta.json)<br>[results/README.md](README.md) | `EPYC 4345P`<br>`on one virtual server` |
| [`planted-faults`](planted-faults/) | The faults were planted in one server of a virtual cluster. | [README.md](planted-faults/README.md) | `Three virtual servers` |
| [`points`](points/) | One computer hosted the three servers of every round. | [README.md](points/README.md) | `virtual servers on one computer` |
| [`processors`](processors/) | The processor tests used virtual servers on an EPYC 4345P. | [README.md](processors/README.md) | `virtual test servers` |
| [`psql-pair`](psql-pair/) | Postgres ran on a virtual server and its client ran outside. | [README.md](psql-pair/README.md) | `Each server was a virtual one` |
| [`region-in-use`](region-in-use/) | QEMU ran four turns on an EPYC 4345P: four plays, a cluster with a plain server, the installer, and a crash with two machines. | [README.md](region-in-use/README.md) | `QEMU 8.2.2` |
| [`registers`](registers/) | Test servers in QEMU on an EPYC 4345P ran the odd machine. | [README.md](registers/README.md) | `The servers are virtual ones` |
| [`release-gates`](release-gates/) | QEMU ran the release checks on an EPYC 4345P. | [README.md](release-gates/README.md) | `QEMU 8.2.2` |
| [`release-gates-0c6fcfa0f8`](release-gates-0c6fcfa0f8/) | QEMU ran the release checks on an EPYC 4345P. | [README.md](release-gates-0c6fcfa0f8/README.md) | `QEMU 8.2.2` |
| [`release-gates-daaf1fff1e`](release-gates-daaf1fff1e/) | QEMU ran the release checks on an EPYC 4345P. | [README.md](release-gates-daaf1fff1e/README.md) | `QEMU 8.2.2` |
| [`release-gates-59704e324`](release-gates-59704e324/) | QEMU ran the release checks on an EPYC 4345P. | [README.md](release-gates-59704e324/README.md) | `QEMU 8.2.2` |
| [`reports-replayed`](reports-replayed/) | Virtual servers ran five of the nine, and tests without a server ran the other four. | [README.md](reports-replayed/README.md) | `All servers were virtual ones` |
| [`resized`](resized/) | A virtual server crashed after the resize. | [README.md](resized/README.md)<br>[console.txt](resized/console.txt) | `each with one crash of a virtual server`<br>`QEMU` |
| [`restarted`](restarted/) | One virtual server was started again and then crashed. | [README.md](restarted/README.md) | `one virtual server on a shared computer` |
| [`run-plain`](run-plain/) | The panic round used QEMU on an EPYC 4345P. | [meta.json](run-plain/meta.json) | `"rig":"qemu"` |
| [`save-cost-1`](save-cost-1/) | The log lists an EPYC 4345P and separate server and host loads. | [server.txt](save-cost-1/server.txt) | `computer under the server` |
| [`signal`](signal/) | The test interrupted packet delivery on a virtual server. | [README.md](signal/README.md)<br>[console.txt](signal/s5-1-control-ring/console.txt) | `virtual test server`<br>`QEMU` |
| [`silence-cluster-1`](silence-cluster-1/) | The notes link the cluster to the QEMU test setup. | [notes.txt](silence-cluster-1/notes.txt)<br>[server.txt](silence-cluster-1/server.txt) | `tests/qemu/cluster.sh`<br>`computer under the servers` |
| [`silence-cluster-removed-1`](silence-cluster-removed-1/) | One computer hosted the three servers in the address list. | [server.txt](silence-cluster-removed-1/server.txt)<br>[servers.txt](silence-cluster-removed-1/servers.txt) | `computer under the servers`<br>`192.168.160.72` |
| [`started-twice`](started-twice/) | QEMU limited disk reads on an EPYC 4345P. | [README.md](started-twice/README.md) | `QEMU` |
| [`still-1`](still-1/) | The save test used a virtual server in a shared lab. | [notes.txt](still-1/notes.txt) | `virtual computer on a shared lab` |
| [`still-2`](still-2/) | The save test used a virtual server in a shared lab. | [notes.txt](still-2/notes.txt) | `virtual computer on a shared lab` |
| [`stock`](stock/) | The client sessions used QEMU on an EPYC 4345P. | [meta.json](stock/1-ours/1-live/meta.json) | `"rig":"qemu"` |
| [`stop-check`](stop-check/) | QEMU ran the stop checks on an EPYC 4345P. | [README.md](stop-check/README.md) | `QEMU 8.2.2` |
| [`stopped-try`](stopped-try/) | A rented boxd virtual computer hosted the QEMU test. | [how.txt](stopped-try/how.txt) | `rented virtual` |
| [`stops-59704e324`](stops-59704e324/) | The stop test used nested KVM on an EPYC 4345P. | [README.md](stops-59704e324/README.md) | `KVM ran inside KVM` |
| [`strict-kicks-1`](strict-kicks-1/) | The notes place the virtual test server in a shared lab. | [notes.txt](strict-kicks-1/notes.txt) | `shared lab` |
| [`strict-minute-control-1`](strict-minute-control-1/) | The notes place the virtual test server in a shared lab. | [notes.txt](strict-minute-control-1/notes.txt) | `shared lab` |
| [`strict-minute-waits-1`](strict-minute-waits-1/) | The notes place the virtual test server in a shared lab. | [notes.txt](strict-minute-waits-1/notes.txt) | `shared lab` |
| [`strict-two-joins-1`](strict-two-joins-1/) | The notes place the virtual test server in a shared lab. | [notes.txt](strict-two-joins-1/notes.txt) | `shared lab` |
| [`tests-by-hand`](tests-by-hand/) | The manual tests ran in a virtual server on an EPYC 4345P. | [README.md](tests-by-hand/README.md) | `virtual server` |
| [`three-59704e324`](three-59704e324/) | Three virtual servers shared four cores of an EPYC 4345P. | [README.md](three-59704e324/README.md) | `EPYC 4345P` |
| [`three-disks`](three-disks/) | The three-disk round used QEMU on an EPYC 4345P. | [meta.json](three-disks/three-disks-1/1-live/meta.json) | `"rig":"qemu"` |
| [`traps`](traps/) | Two virtual servers ran the trap test on an EPYC 4345P. | [README.md](traps/README.md) | `Both servers were virtual` |
| [`traps-below`](traps-below/) | The trap tests used a virtual server on an EPYC 4345P. | [README.md](traps-below/README.md) | `virtual test server` |
| [`try-boxd`](try-boxd/) | The console shows QEMU and the index names boxd. | [console-1.txt](try-boxd/console-1.txt)<br>[results/README.md](README.md) | `Hardware name: QEMU`<br>`on a boxd machine` |
| [`try-boxd-2`](try-boxd-2/) | The boxd account ran the trial on a QEMU server. | [screen.txt](try-boxd-2/screen.txt)<br>[console-1.txt](try-boxd-2/console-1.txt) | `boxd may not open`<br>`Hardware name: QEMU` |
| [`try-boxd-3`](try-boxd-3/) | The boxd account ran the trial on a QEMU server. | [screen.txt](try-boxd-3/screen.txt)<br>[console-1.txt](try-boxd-3/console-1.txt) | `boxd may not open`<br>`Hardware name: QEMU` |
| [`two-builds`](two-builds/) | The comparison ran both builds on the EPYC 4345P under QEMU. | [new-1.log](two-builds/new-1.log)<br>[README.md](two-builds/README.md) | `planted crash on server 61, qemu`<br>`EPYC 4345P here` |
| [`two-hooks`](two-hooks/) | QEMU made a fresh virtual server for the hooks. | [README.md](two-hooks/README.md) | `tests/qemu/server.sh` |
| [`unlike-halves`](unlike-halves/) | QEMU gave one virtual server two different cache layouts. | [README.md](unlike-halves/README.md) | `QEMU` |
| [`virtax-suite`](virtax-suite/) | One virtual server crashed under the tests on an EPYC 4345P. | [plan.txt](virtax-suite/plan.txt) | `One virtual server on my test computer` |
| [`vx`](vx/) | The crash series used QEMU on an EPYC 4345P. | [meta.json](vx/h-1/judged/2001-live/meta.json) | `"rig":"qemu"` |
| [`ways-to-die`](ways-to-die/) | The cluster used three virtual servers. | [README.md](ways-to-die/README.md) | `Three virtual servers` |
| [`witness-checks`](witness-checks/) | The round record names QEMU and an EPYC 4345P. | [meta.json](witness-checks/1-live/meta.json) | `"rig":"qemu"` |
| [`witness-packets`](witness-packets/) | The round record names QEMU and an EPYC 4345P. | [meta.json](witness-packets/1-live/meta.json) | `"rig":"qemu"` |
| [`witness-packets-no-right`](witness-packets-no-right/) | The round record names QEMU and an EPYC 4345P. | [meta.json](witness-packets-no-right/1-live/meta.json) | `"rig":"qemu"` |
| [`witness-silent`](witness-silent/) | The cut connection test used QEMU on an EPYC 4345P. | [meta.json](witness-silent/1-cut/meta.json) | `"rig":"qemu"` |
| [`worker-or-monitor-dead`](worker-or-monitor-dead/) | QEMU ran the server of each round. | [README.md](worker-or-monitor-dead/README.md) | `virtual servers, 969a6ec05115` |
| [`worker-restarts`](worker-restarts/) | One virtual server hosted all four machines on a shared computer. | [README.md](worker-restarts/README.md) | `One virtual server` |
| [`zeros-at-the-start`](zeros-at-the-start/) | The UEFI test used a virtual server on an EPYC 4345P. | [README.md](zeros-at-the-start/README.md) | `virtual server` |

## No server at all

| Folder | Evidence | File | Find |
| --- | --- | --- | --- |
| [`disk-given-away`](disk-given-away/) | One computer ran both sides of the disk transfer. | [README.md](disk-given-away/README.md) | `on one computer` |
| [`disk-server-killed`](disk-server-killed/) | The test killed storage processes on a Windows PC. | [README.md](disk-server-killed/README.md) | `WSL 2` |
| [`disk-takeover`](disk-takeover/) | Two processes handed over the disk without a crash. | [handover.txt](disk-takeover/handover.txt) | `Both servers are processes` |
| [`disk-takeover-waits-for-word`](disk-takeover-waits-for-word/) | The control used two processes and a test program. | [handover.txt](disk-takeover-waits-for-word/handover.txt) | `Both servers are processes` |
| [`disk-write-time`](disk-write-time/) | The write timer used a folder in local Linux memory. | [latency.txt](disk-write-time/latency.txt) | `tmpfs` |
| [`keep-calls-1`](keep-calls-1/) | The test compared monitor calls to the kernel. | [rounds.txt](keep-calls-1/rounds.txt) | `calls to vhost` |
| [`silent-monitor-1`](silent-monitor-1/) | One process ran the worker, cluster and storage code. | [README.txt](silent-monitor-1/README.txt) | `one test process` |
| [`silent-monitor-2`](silent-monitor-2/) | The guest was a test program and only the worker restarted. | [README.md](silent-monitor-2/README.md) | `no virtual machine` |
| [`state-1`](state-1/) | The test compared saved clock data on an EPYC 4345P. | [compared.txt](state-1/compared.txt)<br>[where.txt](state-1/where.txt) | `clock.host_tsc`<br>`EPYC 4345P` |
| [`state-2`](state-2/) | The test compared saved clock data on an EPYC 4345P. | [compared.txt](state-2/compared.txt)<br>[where.txt](state-2/where.txt) | `clock.host_tsc`<br>`EPYC 4345P` |
| [`state-4`](state-4/) | The test compared timer data on an EPYC 4345P. | [compared.txt](state-4/compared.txt)<br>[where.txt](state-4/where.txt) | `a timer that had fired`<br>`EPYC 4345P` |
| [`stops`](stops/) | The test stopped the monitor on an EPYC 4345P. | [stops.txt](stops/stops.txt)<br>[meta](stops/meta) | `stopped Received Given`<br>`EPYC 4345P` |

## The files do not say

Some records leave the host open. Others cover more than one place or have no run.

| Folder | Evidence | File | Find |
| --- | --- | --- | --- |
| [`behind-0.1.18`](behind-0.1.18/) | The log names the cluster leader but gives no host. | [behind.jsonl](behind-0.1.18/behind.jsonl) | `ctl-2` |
| [`behind-0.1.19-crash`](behind-0.1.19-crash/) | The crash log names the leader but gives no host. | [behind.jsonl](behind-0.1.19-crash/behind.jsonl) | `ctl-2` |
| [`behind-0.1.19-held`](behind-0.1.19-held/) | The wait log identifies the leader but gives no host. | [behind.jsonl](behind-0.1.19-held/behind.jsonl) | `ctl-2` |
| [`burst-1`](burst-1/) | The load reading leaves the host unnamed. | [server.txt](burst-1/server.txt) | `computer under the server` |
| [`hold-1`](hold-1/) | The log gives two loads but no host name. | [server.txt](hold-1/server.txt) | `computer under the server` |
| [`hold-control-1`](hold-control-1/) | The log gives two loads but no host name. | [server.txt](hold-control-1/server.txt) | `computer under the server` |
| [`silence-1`](silence-1/) | The load reading leaves the host unnamed. | [server.txt](silence-1/server.txt) | `computer under the server` |
| [`superseded`](superseded/) | Some earlier trials show QEMU but others lack server records. | [README.md](superseded/README.md)<br>[disk-list-thrown-away/1-storm-used-index/1](superseded/disk-list-thrown-away/1-storm-used-index/1) | `earlier versions`<br>`QEMU` |
| [`watching-cost`](watching-cost/) | GitHub hosted the delay tests and the lab measured the cost. | [README.md](watching-cost/README.md)<br>[README.md](watching-cost/README.md) | `lab's computer`<br>`GitHub's public computers` |
