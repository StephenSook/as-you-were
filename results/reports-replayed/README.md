# My reports to virtax, played again on newer releases

Before the hand-in I had seven reports about faults that virtax's makers confirmed. On 29 December 2026 I played all seven again on v0.1.25, their newest release then. **In six of them the fault was there on an older release and was not seen in these runs on v0.1.25.** The seventh, 2172, is repaired in part, as its makers say: the connection is no longer reset, but a download still stops.

On the same day virtax's makers published v0.1.26, which repairs two more faults that I had reported and that they had confirmed, 2842 and 2889. **Both were still there on v0.1.25, and neither was seen in these runs on v0.1.26.** That makes eight of nine. The first seven were not played on v0.1.26. A tenth report, [2966](https://github.com/boxd-sh/virtax/issues/2966), was confirmed later on that day and is not played here.

"Not seen in these runs" is all that a run like this can say. Nothing of virtax's source was changed. The plans were written before the runs.

| Report | What was played | On an older release | On v0.1.25 |
|---|---|---|---|
| [2024](https://github.com/boxd-sh/virtax/issues/2024): an older write lands on top of a newer one that was answered | the test in the report, 10 runs | v0.1.20: 6 of 10 runs failed | 10 of 10 passed |
| [2057](https://github.com/boxd-sh/virtax/issues/2057): a flushed write is gone after a restart, when the cluster missed a freeze | the test in the report, 10 runs | v0.1.20: 10 of 10 failed | 10 of 10 passed |
| [2069](https://github.com/boxd-sh/virtax/issues/2069): a disk opens with most of its blocks as zeros | the tests in the report, 10 runs | v0.1.20: 10 of 10 failed | 10 of 10 passed |
| [2164](https://github.com/boxd-sh/virtax/issues/2164): a worker that starts again lets go of a running machine's disk | a machine whose monitor is held still for 6 s, 3 times | v0.1.19: the disk had no holder in 3 of 3 | it had its holder in 3 of 3 |
| [2199](https://github.com/boxd-sh/virtax/issues/2199): udev writes another address over that of the worker's device | the worker makes its device anew, 150 times | v0.1.19: 11 of 150 wrong | 0 of 150 wrong |
| [2370](https://github.com/boxd-sh/virtax/issues/2370): a command with `--wait` never comes back | a machine is resumed, 1,200 times through control nodes that do not lead | v0.1.19: 6 of 1,200 calls did not come back | all 1,200 came back, 16 of them after 3.0 s |
| [2172](https://github.com/boxd-sh/virtax/issues/2172): a connection that a machine opened is reset when the worker that it left restarts | a machine only reads from a server outside, is moved, and the worker it left restarts, 3 times | v0.1.19: reset after 7 to 8 s in 3 of 3 | not reset in 3 of 3, **but nothing more came through** in the 90 s that I looked, 3 of 3 |

| Report | What was played | On v0.1.25 | On v0.1.26 |
|---|---|---|---|
| [2842](https://github.com/boxd-sh/virtax/issues/2842): a worker that ended in the middle of a move later lets its old paused copy run | the three tests in the report, 5 runs | each failed in 5 of 5 | each passed in 5 of 5 |
| [2889](https://github.com/boxd-sh/virtax/issues/2889): each wake leaves a connection open in the machine's init, until it runs out of files | a machine hibernates and wakes again and again, up to 1,100 times | one more socket stayed open with each wake, and at wake 1,000 init was out of files | 12 or 13 sockets in use from wake 50 to wake 1,100, and init answered |

<!-- not a result: uncounted runs, their files are in this folder -->

## How each was played

**The three storage tests** ([`storage.sh`](storage.sh.txt), [`tests/`](tests/)). A program copied them out of the reports as they stand on GitHub. Here their names end with `.txt`, because they belong to a crate of virtax and to none of this repository. `overwritten.rs` is a file of its own in `worker/storage/tests`, and the other two go to the end of `worker/storage/tests/engine.rs`:

```
cargo test --locked -p virtax-storage --test overwritten -- --nocapture
cargo test --locked -p virtax-storage --test engine -- a_write_after_a_freeze
cargo test --locked -p virtax-storage --test engine -- a_disk_is_as_flushed_when
```

- **2024 is a race.** A run can pass with the fault there: on v0.1.20 four of ten did. Ten passes in a row on v0.1.25 say much, but they are no proof.
- 2057 and 2069 each have a control in the report, in which nothing goes wrong on purpose. It passed in every run on both releases. [`storage/all-runs.txt`](storage/all-runs.txt) has each run.

**2199 and 2164** ([`by-hand.sh`](by-hand.sh.txt)). Two new virtual servers, one with v0.1.19 and one with v0.1.25, both as their makers publish them, and the same script on both.

- For 2199 the worker is stopped, its device is taken away, and the worker is started. Then the address is read. That was done 150 times, and it is not the start of a server, which the report speaks of.
- For 2164 the monitor of a running machine gets a SIGSTOP, the worker is started again, and 6 s later the monitor goes on. 15 s after that `virtax-control layers` says who holds the disk. On v0.1.19 the worker's log says each time: `no machine here uses this warm volume; it is dropped`. On v0.1.25 it never does. Twice on each release the same was done without holding the monitor still, and the holder stayed. <!-- not a result: read in the files of 2164/ -->
- **The older release here is v0.1.19, and the two reports are about v0.1.21.** Both faults are in both.
- The first run of the script stopped before 2164, because it asked for a machine too early. Its files are the ones in `2199/`. The script was repaired, and the plan says so.
- The small test of 2164 failed on v0.1.21 as in the report, 5 of 5. On v0.1.25 it shows nothing: virtax's own test files have changed, my patch no longer fits them, and it was not built. <!-- not a result: 2164/the-small-test.txt -->

**2370** ([`waits.py`](2370/waits.py), [`cluster.sh`](2370/cluster.sh.txt)). Three virtual servers, each with a control node, and `VIRTAX_API` set to one of them. The report used `vx machine create --point ... --wait`. Here it is `vx machine start --wait` and `vx machine resume --wait`, which wait in the same function of the code (`until` in `cli/src/arrive.rs`).

| Command | Asked of | v0.1.19: did not come back | v0.1.25: did not come back |
|---|---|---:|---:|
| start, 15 s at most | a control node that does not lead | 1 of 60 | 0 of 60 |
| start | the leader | 0 of 30 | 0 of 30 |
| resume, 5 s at most | a control node that does not lead | 2 of 240 | 0 of 240 |
| resume | the leader | 0 of 60 | 0 of 60 |
| resume, the longer run | a control node that does not lead | 6 of 1,200 | 0 of 1,200 |
| resume, the longer run | the leader | 0 of 300 | 0 of 300 |

- **The moment that caused it still comes on v0.1.25, and the command now gets over it.** In the longer run 16 calls took 3.01 to 3.02 s, and the others at most a few hundredths of a second. That is what the code says too: since then a waiting command also looks at the machine every 3 s (`READ_EVERY` in `cli/src/arrive.rs`). On v0.1.19 it only waits for the next event. <!-- not a result: read in 2370/resume-many-v0.1.25.txt -->
- The plan had only the first kind. With 1 of 60 on v0.1.19, 60 good calls on v0.1.25 say little, so the second kind was added, and then its longer run. The plan says when. Each time that was before the same kind was looked at on v0.1.25.
- Earlier tries stopped at faults of my script. They are named in the plan.

**2172** ([`away.sh`](2172/away.sh.txt), [`outside.py`](2172/outside.py), [`client.py`](2172/client.py)). The same three servers and a fourth one, which is outside and sends about 20 kB a second to whoever connects. A machine connects to it, moves to the other worker, and then the worker that it left restarts as usual.

| The machine | Release | Reset | In the 90 s after the restart was ordered |
|---|---|---:|---|
| only reads | v0.1.19 | 3 of 3 | reset after 7.4, 8.2 and 7.4 s |
| only reads | v0.1.25 | 0 of 3 | nothing more was taken, from 2.4 to 2.7 s on |
| also sends one byte every 5 s | v0.1.19 | 2 of 2 | reset after 7.9 and about 8 s |
| also sends one byte every 5 s | v0.1.25 | 0 of 2 | it went on, after 27.1 and 13.9 s, and everything was taken |
| only reads, and nothing restarts | v0.1.25 | 0 of 1 | everything was taken |

- **virtax's makers say this themselves.** They repaired it in two steps, the second is not built, and they wrote in the report that a connection on which only the outside sends can still end. What becomes of it after the 90 s I did not look at.
- The kind in which the machine also sends was added to the plan after the first round, because of what they wrote. The plan says so.
- A first try showed nothing, because of two faults of my script. In the last round on v0.1.19 the lines of two connections were written into each other, and my script stopped at that. Its time is read by hand from `2172/v0.1.19-sends-2.txt`. <!-- not a result: read in that file -->

**2842** ([`old-copy.patch`](2842/old-copy.patch), [`run.sh`](2842/run.sh.txt)). The patch stands at the end of the report and changes one test file of virtax. It fits both releases as it is.

```
cargo test --locked -p virtax-worker --bin virtax-worker an_old_copy
```

- They are virtax's own worker tests with their stand-ins, as in the report, and not two servers.
- Beside them ran virtax's three tests of a switch that is cut short, 5 times on each release. They passed each time, so the tests themselves were in order. [`2842/all-runs.txt`](2842/all-runs.txt) has each run.
- Two starts before that played nothing: the patch was taken out of the report wrongly, and then the test did not build.

**2889** ([`inside.sh`](2889/inside.sh.txt), [`both.sh`](2889/both.sh.txt)). Two new virtual servers side by side, one with each release as its makers publish it, and one machine of 128 MiB on each.

| | v0.1.25 | v0.1.26 |
|---|---:|---:|
| Sockets in use in the machine after its start | 5 | 5 |
| 70 s after 5 wakes, 5 s apart | 10 | 5 |
| After 500 wakes, about 1.2 s apart | 528 | 12 |
| After 950 | 978 | 12 |
| After 1,000 | `vx machine exec` fails: "EMFILE: Too many open files" | 12 |
| After 1,100 | not played | 12 |

<!-- not a result: read in the two files of 2889/ -->

- Asking the machine six times without a wake changed nothing, on both.
- On v0.1.25 `exec` failed still 70 s after its last wake, and the worker's log said: `init does not answer yet: code: 'Internal error', message: "Too many open files (os error 24)"`.
- The report also says that init then spins. I did not see that here: the monitors took next to no processor time 80 s after wake 1,000. The report had that from two wakes later on, and I stopped after one.
- v0.1.26 closes such a connection "within a minute", by its release notes. So a few are always open while the wakes come this fast.

## The plans

| Plan | Written, UTC on 29 December | SHA-256 before the first run |
|---|---|---|
| [`plans/storage.md`](plans/storage.md) | 03:05 | `ed2bb04974a340f3e8fd24900d501cb23ade11d0e0af5623b740d24b12bea9ac` |
| [`plans/by-hand.md`](plans/by-hand.md) | 03:15 | `a32c2adcecb8fb7b4b4b1e45815bd22f376a9f856044465aa089ea295caa0973`, without the line that was added later |
| [`plans/2370.md`](plans/2370.md) | 03:23 | not taken before the run |
| [`plans/2842.md`](plans/2842.md) | 05:56 | `b9291262b1ee492e3b15e6d2307212bf3eeeeac09dca33a6ebfea5469fa15152`, without what was added later |
| [`plans/2889.md`](plans/2889.md) | 05:57 | `2eb8f27fd4b521cf9a90ecaea220e4b09b2cda2d161c7fdfd6512a6f6f72b2b2` |
| [`plans/2172.md`](plans/2172.md) | 03:26 | `ede2fc93ca88916d1aa3b00744b89a4d81578f3b3bd95acc079c9fe6b32411b9`, without what was added later |

They were not public before the runs, so these sums are my own word.

The computer has an AMD EPYC 4345P, and other work ran on it. All servers were virtual ones. Folders of that computer are taken out of the files. The shell scripts are as they were played, without their first line (`#!/bin/bash`), and end in `.txt`.
