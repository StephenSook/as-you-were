# The numbers on the front page

## Which build each one is from

The build of a release is made once. Rounds were played while we built, so the numbers of `README.md` are from several builds of ours. A build is named by its commit, and each folder has the raw files.

| What `README.md` shows | Our build | virtax beside it | Files |
| --- | --- | --- | --- |
| The session of `psql`, and those of `redis-cli` and `curl` | 35828c8be2ca | v0.1.19 | `results/stock` |
| The line on v0.1.21 | 036859a4fe9a | v0.1.21 | `results/on-0121` |
| The real server | 35828c8be2ca | v0.1.19 | `results/rented-1`, `results/rented-controls-1` |
| The table of virtual servers | 00354d0e3820 | v0.1.19, one line on v0.1.18 | `results/vx`, `results/plain-0.1.19-1` and those beside it |
| The cluster, and one server of three | 00354d0e3820 | v0.1.19 | `results/cluster-ours`, `results/cluster-plain-old`, `results/one-of-three` |
| The power cuts | 9527884d4f04 | v0.1.19 | `results/disk-power` |
| The crashes with our build on computers of GitHub | 9f075e0ac7ff | v0.1.19 in most of them | `results/github-ours` |
| Ten jobs on computers of GitHub, and the boxd machine | - | v0.1.18 | `results/ten-github-2.txt`, `results/try-boxd-3` |

## What the table of virtual servers leaves out

- Both columns are virtual servers with processors by AMD, and the crash is a panic of the server's Linux that we ordered with `sysrq`.
- Two programs measured them, both from outside and over connections through `vx port`. The left one had one machine on the server, the right one twelve.
- The judges look at one machine of the twelve. The other eleven went on too, but only a simple listener heard them.
- The writes are the ones that the machine had confirmed to the caller when the panic was seen on the server's console. The program on the left writes nothing to a disk, so its cell comes from three other crashes of virtax v0.1.19 alone, made and judged by the programs on the right: `results/witness-checks`. That virtax alone loses such writes is its documented design. <!-- fact: control-plain-confirmed-before-on-disk, vx-confirmed-before-on-disk-qemu-00354d0e-00354d0e -->
- On the right the servers were newly installed and crashed once. Our test loaded the second Linux there, from the parts that the installer brings, and not the installer's own service.
- The dash: the program on the right opens a new connection only when the old ones are done, so it does not show how soon one is answered.

The round `results/plain-0.1.19-calm`, without a crash, kept all three: so it is the crash that takes them. The line on v0.1.18 says silent where the old connection got neither an answer nor a reset for two minutes or longer, although the new Linux had answered a new one. <!-- not a result: what a word in the table means -->

## The cluster: the writes, and the age of the machines

| After the crash | Three runs with As You Were | Three runs of virtax v0.1.19 alone |
| --- | ---: | ---: |
| Those of them that were confirmed before the order to crash was given | 1,282 of 1,282 | 0 of 1,337 <!-- fact: cluster-ours-confirmed-before-order-on-disk, cluster-plain-old-confirmed-before-order-on-disk --> |

From the first of these writes until the panic was seen on the console of the machine's server it was 2.7 s at the longest. <!-- fact: cluster-ours-wrote-s, cluster-plain-old-wrote-s -->
What virtax alone had written earlier was there: the marker that each machine wrote when it started was on 24 of 24 disks. <!-- fact: cluster-plain-old-marker-kept -->
The machines were 141.9 s old by then. In another kind of run they were 21.5 s old, and it was on 0 of 24: `docs/CLUSTER-TEST.md` says why (middle values). <!-- fact: cluster-plain-old-machine-age-s, cluster-plain-young-machine-age-s, cluster-plain-young-marker-kept -->

## The ten jobs on computers of GitHub

Each was `./try --yes` from nothing, with virtax v0.1.18 alone, and each ended with a whole round. <!-- fact: try-public-ended --> They recorded the packets and the console besides, to see why some old connections get no word after the crash. So they are not counted in the table of `README.md`.

## The crashes with our build on computers of GitHub

`results/github-ours/all-rounds.txt` lists all 33, in five runs and with one build. After 21 of 22 judged crashes the machine carried on, and one round is LOST. Eleven have no verdict. <!-- fact: ours-public-carried-on, ours-public-lost, ours-public-not-judged -->
In 20 of 21 rounds that carried on we asked that connection only until 8.9 to 18.8 s after the crash, so a loss as late as this one would not have shown there. <!-- fact: ours-public-asked-shorter, ours-public-last-answer-shortest, ours-public-asked-shorter-longest -->
The files of the first five and of the lost one are in `results/github-ours`. Those of the others are only in the public runs, where GitHub keeps them until 7 January 2027.

## What `./try forget` leaves

The packages that `./try` installed, your membership in the group `kvm`, and the files that it loaded. It says where those are, and which two commands take the others back.
