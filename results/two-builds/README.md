# Is it the build that waits longer, or the computer?

With 59704e324c85, called the release on this page, the silences of a crashed cluster were about twice as long as on 24 December with the build 00354d0e3820 ([the six runs](../three-59704e324/README.md)). The two series had different computers under their servers. So both builds were run once more on the computer of the release, in two pairs.

**It is the computer.** On this one the older build waited as long as the release. These four runs count for no number of ours: they are two of each build, so they point somewhere and do not prove it.

| All three servers crash, eight machines | 00354d0e3820 | 59704e324c85 |
|---|---:|---:|
| Pair 1: middle of the eight silences | 3,527 ms (3,465 to 3,698) | 3,499 ms (3,427 to 3,570) <!-- not a result: uncounted runs, tests/rounds/test_two_builds.py --> |
| Pair 1: load of the computer in the minute before the order | 23.9 | 15.7 |
| Pair 2: middle of the eight silences | 3,410 ms (3,172 to 3,628) | 2,964 ms (2,789 to 3,118) <!-- not a result: uncounted runs, tests/rounds/test_two_builds.py --> |
| Pair 2: load of the computer in the minute before the order | 1.8 | 1.8 |
| In the counted runs of that build | 1.6 s, on the other computer | 3.3 s, on this one <!-- fact: cluster-ours-silent-s, three-59704e324-all-silent-s --> |

"The same" was fixed before the first of them: the larger middle is at most 1.2 times the smaller one. It is 1.01 times in pair 1 and 1.15 times in pair 2, and there the older build is the slower one. All machines went on in all four runs.

**Why there are two pairs.** During pair 1 a build of other work ran on the other half of the computer, and we saw that only afterwards. In pair 2 nothing could be built, the other half was busy for less than 2 percent of its time, and the release went before the older build. A third pair was ruled out before, whatever would come out.

What is left is the computer, and how much of it the servers had: 4 of the 8 cores of an AMD EPYC 4345P here, and all 6 of an EPYC 4245P on 24 December.

## Which step takes longer

Milliseconds on the clock of the second Linux, from the consoles of servers 2 and 3. That clock begins a little after the crash. Pair 2 stands here, and pair 1 is in the files.

| Step | 00354d0e3820, here | 59704e324c85, here | 00354d0e3820, 24 December |
|---|---:|---:|---:|
| The worker is told of its machines | 1,544 and 1,534 | 1,331 and 1,266 | 763 to 772 |
| The server's own drives are there | 1,779 and 1,617 | 1,457 and 1,409 | 842 to 942 |
| The network is there | 3,325 and 2,950 | 2,586 and 2,750 | 1,191 to 1,367 |

The part that grew most is from the drives to the network: 1.1 to 1.5 s here with both builds, and 0.33 to 0.44 s on 24 December. On the rented server, which is a real one, the release took 583, 594 and 594 ms for it.

Most of that part is one step, `worker: opened`. In it virtax's network is opened again: its tables and devices are made, and its programs are loaded, which Linux checks as it takes them. In the run of the older build in pair 2 it took 1,256 and 909 ms. On the rented server it took 133 to 137 ms with an earlier build of ours ([its files](../rented-1/README.md)), and 129 to 135 ms with the release. We have not measured how much of the step is Linux's check, and we do not know why it takes so much longer in these virtual servers.

For the release in pair 2 only the start of that list is there, because our test cut long lines off. It was put right while the second run of the pair was under way, so the older build shows the step here and the release does not.

## What this does not show

- Two runs of each build are few, and pair 1 was disturbed.
- Only the crash of all three servers was run, not that of one alone.
- That the leader of the cluster comes later here was not looked at by itself. It came after 8.9 and 10.8 s with the older build, and after 11.9 and 9.7 s with the release.

## The files

`orders.txt` is the list of pair 1 with the rule, and `orders-2.txt` that of pair 2. Each has below it what the program and we wrote down while it was played. `old-1` and `old-2` are the runs with 00354d0e3820, `new-1` and `new-2` those with 59704e324c85. Each `.tar.xz` holds everything that the callers, the machines and the servers' consoles said, and each `.log` what the test printed. `tests/rounds/test_two_builds.py` unpacks the four, has both judges read every round again, and holds this page against what comes out. `*.other-half.txt` has a line for each 5 seconds of a run of pair 2: the time, the load, and how busy the other half of the computer was, in percent.
