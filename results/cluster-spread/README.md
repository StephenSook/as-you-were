# The three servers crash one after the other

Three virtual servers run one virtax cluster. Eight machines run on two of them, four on each. Each server panics once, at its own time, and all three crashes come within a minute. A seed drew the order of the servers and the times between their crashes. When the servers are back, one more machine is made, and it has to answer.

- `orders.txt`: the plan of the 33 runs, published before the first one began. Below it, unchanged, is what the program that worked through the list wrote down as it played them: when each run began, with the load of the computer then, and what it ended with.
- `ours-0c6fcfa0f832`: 30 runs with my build of commit 0c6fcfa0f832.
- `plain-0.1.19`: 3 runs with virtax v0.1.19 alone, as the control. Each has the times and the worker of one of my runs, and was played right after it.
- `tools`: the tests that judged the runs, as they were then (see below).
- `verdicts.txt`: what the runs wrote of themselves as they ended, and the runs in the scan window (see below). `verdicts.py` writes it.

In each folder, `<run>.tar.xz` holds all the files of one run: everything that the callers, the machines and the servers' consoles said. `summary.txt` is counted from the archives.

## What the runs show

- 29 of my 30 runs passed. In each of them all eight machines went on through the three crashes, and the ninth machine was made and answered.
- run-27 did not pass. Its eight machines went on by its own files, and they are not counted, because the run itself failed before its ninth machine was made. So 232 of 240 machines count as having gone on.
- 29 of 30 new machines answered.
- A machine that went on was silent for 4.3 s at its longest pause, in the middle of the 232, and for 8.2 s at the most. No run failed because a pause was long.
- In 2 of the 90 server crashes, virtax called the worker that had crashed dead: worker-2 in run-25, and worker-3 in run-26. summary.txt says after how many seconds. All eight machines of both runs went on.
- virtax alone: 0 of 3 runs passed, and none of its 24 machines went on. Its servers restarted, and its machines were started again from their disks. In all three runs the new machine was made and answered.
- In plain-3, the rounds of machines 2 and 6 do not count. While their server was away, no request of their caller and no line that their guest was asked for was waiting. So their files cannot show what the crash did to the machine's connection (`no_request_met_the_crash`). The judge then marks the run itself as not as planned (`round_does_not_count`), and it ended with 1. 22 of the 24 rounds of the controls count, and in none of the 24 did the machine go on.

The plan expected 30 of 30 runs, 240 of 240 machines and 30 of 30 new machines with my build, and 0 of 3 with virtax alone.

Before run-1, trial-9 was played as the plan says, with the same build and tests. It passed. It counts for no number, and its files are not in this folder.

## What happened in run-27

The eight machines went on through all three crashes. Then the test asked for the ninth machine on worker-3. My own tool raised `ValueError: missing or ambiguous run label` (`new.jsonl` in `run-27.tar.xz`). Its journal for that machine, which is on the lab computer and not in the archive, holds one line: that it was about to make the machine's disk. Why the tool did not find its label is not known. I name no cause until I have played it again.

## The scan window

On the same computer, another job scanned the whole repository for secrets, with 4 processors at the lowest priority, at some time between about 01:30 and 02:40 UTC. 8 of my 29 judged runs lie in that window: run-22 to run-30, without run-27. The other 21 lie before it. The two groups do not differ:

- the median of each run's longest silence: 5,825.5 ms in the window, 5,452 ms before it;
- the median of the runs' medians: 4,124 ms in the window, 4,182.5 ms before it;
- the median load as a run began: 1.8 in the window, 1.9 before it;
- the median time of a run: 222.5 s in the window, 210 s before it.

No build ran beside any of the 33 runs (`builds that run: 0` in `orders.txt`).

## The tests that judged the runs

Each run was judged when it ended, by the tests of commit 0c6fcfa0f832, and wrote its `verdict.json`. That commit is not on this branch, so `tools` keeps every file that the judging reads, each as it was at that commit. `tools/BLOBS.txt` names each one with its git blob id, and `tests/rounds/test_cluster_spread.py` fails when a file differs from it.

One file of `tools` was changed after the runs, in commit 421269226eb1d603a4ae8349d68d48a518475e34: the reader of `orders.txt`, so that it reads the plan's line of when it was written. Before, it read that time only with a fraction of a second, and it refused this list. The summaries were written with that change. They say the same as the `verdict.json` files that the runs wrote, and a test holds the two against each other.

To count everything again (the second judge is written in Go, so it needs `go`):

```
python3 results/cluster-spread/tools/tests/rounds/cluster_sum.py --check results/cluster-spread/ours-0c6fcfa0f832 results/cluster-spread/plain-0.1.19
python3 results/cluster-spread/verdicts.py --check
```

## What this does not show

- No real server is in these runs. The servers are virtual, on one computer, and the network between them is inside that computer.
- Other work ran on the other half of the computer's processors. So the times are those of a busy computer, and no measurement.
- No server crashes a second time before it is back, the cluster is never full, and every server comes back.
- Why run-27's ninth machine was not made.
- virtax alone has 3 runs, and not 30.
- The crash is a panic. A server that loses its power has nothing left in memory.
