# virtax's repair of issue 2164, in the test that shows the fault

We reported that virtax's worker lets a running machine's disk go when it is started again and the machine's monitor is slow to answer ([issue 2164](https://github.com/boxd-sh/virtax/issues/2164)). virtax's makers repaired it on their main branch on 25 December 2026, in [#2173](https://github.com/boxd-sh/virtax/pull/2173). v0.1.21 does not have the repair, and v0.1.22 of 26 December has it. The turns here were played on two commits of that branch and not on the release.

**With the repair the test let no disk go, in 5 of 5 turns. At the commit just before it on virtax's main branch, the disk was let go in 5 of 5.**

A turn is one run of one test. A worker, its storage server and the cluster run in the test's own process, and a guest writes to its disk all the time. Then the worker is started again. The machine's monitor lives on, and takes 3 s for each answer. The worker waits 2 s for one. In the control the monitor takes 1 s, and all else is the same.

| virtax's code | The monitor answers after | The test passed | The disk was let go | Its link ended | A holder is named at the end |
|---|---:|---:|---:|---:|---:|
| before the repair, eb9615f39c2d | 3 s | 0 of 5 | 5 | 5 | 0 |
| before the repair, eb9615f39c2d | 1 s | 5 of 5 | 0 | 0 | 5 |
| the repair, 27841f519fb2 | 3 s | 5 of 5 | 0 | 0 | 5 |
| the repair, 27841f519fb2 | 1 s | 5 of 5 | 0 | 0 | 5 |

In none of the 20 turns did a request of the guest fail, and every block held what was written last.

`turns/` has one log for each turn: `before` or `repair`, the turn, and the seconds. `run.txt` is what the run printed, with the sums of the two test programs; there the builds are called `main` and `pr2173`, and the folder's path is taken out. `count.py` makes `count.txt` from the logs.

## How it was played

The test is `test.patch`. It changes files of virtax's tests only, and it is the same for both builds:

```
git apply test.patch
cargo test --locked -p virtax-worker --bin virtax-worker a_worker_beside_a_vmm_that_answers_after
```

The turns ran one after another from 22:18 to 22:27 UTC on 25 December 2026, the two builds in turn, on a computer that other work kept busy too (load 4.7 to 11.4). The repair was merged at 22:26 UTC, as commit 69e712195db9. There the folder `worker/bin` is byte for byte that of 27841f519. The merged commit itself was not played.

## What this does not show

- The monitor is a stand-in that answers late, and the guest is a test that speaks to the storage server. No real monitor and no virtual machine was part of it, as in [the first run on v0.1.19](../silent-monitor-1/README.txt).
- One worker was started again, and no server crashed.
- A monitor that never answers was not tried.
