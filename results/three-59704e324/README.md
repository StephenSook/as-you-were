# Three servers crash, and one of three, with the build 59704e324c85

Three virtual servers run one virtax cluster, and two of them have four machines each. These six runs repeat those of [cluster-ours](../cluster-ours/README.md) and [one-of-three](../one-of-three/README.md) with the build 59704e324c85. They are counted by themselves, and the older numbers stay as they are.

- `all`: three runs in which the Linux of all three servers panics by one order
- `one`: three runs in which server 2 or server 3 panics by itself, and the two others stay up
- `orders.txt`: the list, written and committed before the first run, and what the program wrote down while it played it

## The silences are about twice as long as on 24 December

A silence is the longest time without an answer that a caller saw on its one connection. The middle value is the mean of the two in the middle.

| | These runs | The runs of 24 December |
|---|---|---|
| Build | 59704e324c85 | 00354d0e3820 |
| Computer under the servers | AMD EPYC 4345P with 8 cores. 4 of them were kept for the runs | AMD EPYC 4245P with 6 cores, all of them for the runs |
| Silence, all three crash | 2.7 to 5.6 s, 3.3 in the middle | 1.4 to 2.3 s, 1.6 in the middle <!-- fact: three-59704e324-all-silent-s, cluster-ours-silent-s --> |
| Silence, one of three crashes | 3.3 to 5.2 s, 3.8 in the middle | 1.3 to 2.4 s, 2.2 in the middle <!-- fact: three-59704e324-one-silent-s, one-of-three-ours-silent-s --> |
| The cluster has a leader again, all three crash | after 8.9 to 14.1 s, 11.8 in the middle | after 4.4 to 5.0 s, 5.0 in the middle <!-- fact: three-59704e324-all-leader-s, cluster-ours-leader-s --> |

It seems to be the computer and not the build: on this one the older build waited as long, in [two uncounted runs of each](../two-builds/README.md). The silences also grew from run to run on the same servers: the middle of all-1 is 2.8 s, that of all-3 is 3.5 s, and that of one-3 is 5.0 s. <!-- not a result: the middle of each run, from its rounds.jsonl -->

## The files

In each folder `<n>.tar.xz` holds the files of run `<n>`: everything that the callers, the machines and the servers' consoles said. `<n>.log` is what the test printed. `summary.txt` is counted from the archives. What the files are is in [tests/rounds/README.md](../../tests/rounds/README.md), and `python3 tests/rounds/cluster_sum.py --check results/three-59704e324/all results/three-59704e324/one` counts everything again.

`1.tar.xz` in `all` is all-1 of the list, and `1.tar.xz` in `one` is one-1. The others go by the same rule.

The folder `1` in `all` is all-1 unpacked, so that you can read it here without loading an archive. The website plays this run. It was not chosen for what it shows: it is the one with the lowest number. The check ends with an error if the folder and its archive differ in one byte.

all-1 waited in its place from 19:01:21 to 19:04:41 UTC, because a test program of other work still ran on the other half of the computer. It began when that had ended, so none of the six ran beside it. The load in its line comes in part from that work.

## What this does not show

- There is no new control. The runs of virtax alone are those of 24 December, on another computer: `results/cluster-plain-old`, and `plain` in `results/one-of-three`.
- The servers had been in use before, for the rounds in `results/away` and for a trial. Each run starts them anew, and the machines are made anew.
- What the two older folders say of their limits holds here too: virtual servers on one computer, a planted panic, and a pool server that stays up.
