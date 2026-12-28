# Ten crashes in a row whose moments a public beacon picked

**10 of 10: on one virtual server, a machine and both connections to it went on through ten crashes of the server's Linux in a row, with no restart in between. After each one the server was whole and protected again. No limit of the plan was crossed.** It was
played on 28 December 2026, 04:00 to 04:10 UTC, with the build daaf1fff1e64, which is not public yet. It is the third such row, after [the first ten](../README.md) and [the second ten](../ten-joined/README.md).

No person picked the moment of a crash. A public service, drand, gives out a new signed random number every 3 s. The number said when each crash came and on which processor. **No real server is among these rows, and nothing here says that a real one is protected again after
a crash.**

## What the plan had said, and what came

[`third-ten-plan-2.txt`](third-ten-plan-2.txt) was public on 27 December 2026 at 22:36:45 UTC, by GitHub's list of activity of this branch. The line for this start in [`starts.txt`](starts.txt) was public at 22:44:24 UTC, before the two servers of these rows were made.

| | The plan | It came |
|---|---|---|
| The control | loses the machine and both connections at its second crash | it did |
| The machine and both connections | held 10 of 10 | held 10 of 10 |
| The virtual server | whole and protected again 10 of 10 | whole and protected again 10 of 10 |
| Silent | at most 4.3 s at each crash | at most 1,879 ms, at crash 1 |
| Protected again within | 13 s at each crash | at most 8.7 s, at crash 1 |
| Memory away | at most 481 MiB after crash 1, then 257 | 352, then 256 |
| Processors | 4 until the first crash on another one than the server started with, then 3 of 4 | 3 of 4 from crash 1 on |
| The longest wait for the beacon | is told | 0.25 s after the number was due, and no question had to be repeated |
| Draws that fail the check | are named | none: 10 of 10 right, each asked for again after the row |

One control and one row were played by this plan, and there was one start of them. For each of the two the first server that was made is the one that was used. Both got a new disk that starts from the same installed one. We had made that one at 22:38 UTC the evening before, after the plan was public and before the line of this start: a server with this build was
installed, started once without a crash, and shut down. The rows began at 04:00:00, the first moment that the plan allows, when the computer had little else to do.

These limits are wider than those of the row before. By [the older ones](../ten-joined/ten-plan-3.txt), 3.5 and 11 s at the first crash and 2.3 and 8 s at the later ones, none would have been crossed either.

## The ten crashes

| crash | at, UTC | processor | asks: silence, ms | listens: silence, ms | protected again after, s | processors | stays away, MiB | whole |
|---|---|---|---|---|---|---|---|---|
| 1 | 04:03:39 | 1 of 4 | 1,841 | 1,879 | 8.7 | 3 | 352 | yes |
| 2 | 04:04:32 | 0 of 3 | 1,737 | 1,502 | 6.8 | 3 | 256 | yes |
| 3 | 04:05:18 | 1 of 3 | 1,132 | 1,150 | 5.9 | 3 | 256 | yes |
| 4 | 04:06:09 | 2 of 3 | 1,700 | 1,071 | 5.9 | 3 | 256 | yes |
| 5 | 04:06:43 | 1 of 3 | 1,695 | 1,039 | 5.4 | 3 | 256 | yes |
| 6 | 04:07:12 | 0 of 3 | 1,756 | 1,073 | 5.2 | 3 | 256 | yes |
| 7 | 04:07:35 | 1 of 3 | 1,689 | 1,077 | 5.4 | 3 | 256 | yes |
| 8 | 04:08:06 | 2 of 3 | 1,692 | 1,272 | 5.6 | 3 | 256 | yes |
| 9 | 04:08:40 | 2 of 3 | 1,751 | 1,067 | 5.8 | 3 | 256 | yes |
| 10 | 04:09:11 | 0 of 3 | 1,688 | 1,028 | 5.0 | 3 | 256 | yes |

"Asks" is the connection that asks the machine and waits for its answer, "listens" the one to which the machine speaks by itself. The machine's Linux and its program started once. None of the 10,212 lines of both connections is missing, and none came twice. No page of
the machine's memory was wrong. Three programs say that it held: the loop that played the row, and two others from the files alone ([the first ten](../README.md#three-programs-counted) say what they are).

## The ten draws

When the server was protected, the program named the first number that was due 10 s later or more, and asked for it at once. Each time the service answered that it was not there yet. When it was there, it gave the pause and the processor
([`tests/chain/beacon.py`](../../../tests/chain/beacon.py)). The pause begins 2 s after the number is due. With three processors left, a drawn 3 stands for 0.

| crash | number of the round | named at | due at | pause, s | processor drawn | so the crash was due at | the panic came at |
|---|---|---|---|---|---|---|---|
| 1 | 35209082 | 04:03:18 | 04:03:30 | 7 | 1 | 04:03:39 | 04:03:39.417, on 1 of 4 |
| 2 | 35209094 | 04:03:54 | 04:04:06 | 24 | 0 | 04:04:32 | 04:04:32.456, on 0 of 3 |
| 3 | 35209111 | 04:04:44 | 04:04:57 | 19 | 1 | 04:05:18 | 04:05:18.442, on 1 of 3 |
| 4 | 35209126 | 04:05:30 | 04:05:42 | 25 | 2 | 04:06:09 | 04:06:09.657, on 2 of 3 |
| 5 | 35209143 | 04:06:20 | 04:06:33 | 8 | 1 | 04:06:43 | 04:06:43.413, on 1 of 3 |
| 6 | 35209154 | 04:06:55 | 04:07:06 | 4 | 0 | 04:07:12 | 04:07:12.413, on 0 of 3 |
| 7 | 35209163 | 04:07:20 | 04:07:33 | 0 | 1 | 04:07:35 | 04:07:35.419, on 1 of 3 |
| 8 | 35209171 | 04:07:45 | 04:07:57 | 7 | 2 | 04:08:06 | 04:08:06.449, on 2 of 3 |
| 9 | 35209181 | 04:08:15 | 04:08:27 | 11 | 2 | 04:08:40 | 04:08:40.449, on 2 of 3 |
| 10 | 35209193 | 04:08:50 | 04:09:03 | 6 | 3 | 04:09:11 | 04:09:11.396, on 0 of 3 |

Each panic came in the second that its number gives. Anybody can ask the service for these numbers again:

    python3 tests/chain/beacon.py check results/again/beacon/ten --ask

That a round was named before it was due is our own word, with the time in `draws.jsonl`.

## An observation, no result: the first crash on a quiet computer

In the rows of the evening before, the first silence was 3.1 to 3.7 s, and we did not know why. In this one row of ten it was 1.9 s, and the computer under the server had little else to do. Ten rows beside the load of that computer, all on servers of 8,448 to 10,240 MiB:

| Row | Build | Load at the first crash | First silence, the longer one, ms | Protected again after, s |
|---|---|---|---|---|
| [the first ten](../ten) | 7a78a00dbe | 1.1 | 1,719 | 7.8 |
| [the trial](../trial) of the first ten | 7a78a00dbe | 0.7 | 1,723 | 8.1 |
| [the control](../control) of the first ten | 7a78a00dbe | 0.6 | 1,704 | 7.7 |
| [`ten`](ten) | daaf1fff1e | 1.1 | 1,879 | 8.7 |
| [`control`](control) | daaf1fff1e | 1.8 | 1,856 | 8.0 |
| [`three-8960`](../ten-joined/three-8960) | 0c6fcfa0f8 | 2.6 before the row | 3,139 | never, the red row |
| [`three-10240`](../ten-joined/three-10240) | 0c6fcfa0f8 | 4.0 | 3,657 | 10.2 |
| [`control`](../ten-joined/control) of the second ten | 0c6fcfa0f8 | 5.1 | 3,492 | 10.6 |
| [the second ten](../ten-joined/ten) | 0c6fcfa0f8 | 5.5 | 3,414 | 11.0 |
| [`trial`](trial) | see below | 8.7 | 3,661 | 10.5 |

This does not show that the load is the cause. We did not set it on purpose, no plan had asked this question, and the builds are not all the same. At least one row does not fit: a server of 8,960 MiB with an earlier build, whose files are not public yet, was silent for
1.3 s at a load of 8.7. The rows on [larger servers](../shapes) are not in the table, and neither are the two trials below, which had only two processors of the computer. [The page on slow first crashes](../first-crash) has more on this, and it does not know the cause either.

## The trial before

[`trial`](trial) is the trial that the plan names: two crashes on 27 December, 21:05 UTC, to try these programs together. The `raise` programs were those of 592c7376d606, the others those of the build before. It is no part of the ten.

## What this does not show

- A real server. What one did with an earlier build stands on [the page of the second ten](../ten-joined/README.md).
- A busy computer. The second ten had more beside it, and this row had little.
- How often it goes wrong. One row is one start of one virtual server. A fault that comes once in a hundred crashes is most likely not seen here.

## 24 hours of crashes: lost after 12 hours and 41 minutes

[`day-plan-3.txt`](day-plan-3.txt) is the plan for crash after crash for 24 hours, or until the first fault, with the build 16489dd1d84f. It was played on 28 December 2026 and is start 4 in `starts.txt`. **1,082 crashes were held, and at crash 1,083 the row was lost.** The server came back, and the machine on it still answered, but its program did not go on as it has to. The cause is not proven. [Its page](day/README.md) says how it ended, what we saw before, which lead to the cause we have, which rule of the plan we broke, and which draw is flawed.

**Two trials of the script that starts it came before.** They are starts 2 and 3 in `starts.txt`, on 28 December 2026, 04:40 and 05:08 UTC, with the build of the ten, on the two processors that the 24 hours get. They are no rows of a plan, and their times are no measure of speed.

| Trial | Crashes | Held | Whole and protected again | Longest silence, ms | Protected again after at most, s | Lines, none missing and none twice |
|---|---|---|---|---|---|---|
| [`trial-day`](trial-day), 20 minutes | 29 | 29 of 29 | 29 of 29 | 3,513 | 12.1 | 31,300 |
| [`trial-day-2`](trial-day-2), 5 minutes | 8 | 8 of 8 | 8 of 8 | 4,309 | 13.9 | 8,364 |

Between them we changed how the script starts the row. The daily update of the computer under it had restarted some programs in the days before, because it had renewed a library that they use, and the first trial was started in a way that this could have hit too. In 24 hours that would have ended the
row. The second trial was started in a way that the update does not touch, and we have paused the update there as well. This is our own word: no file here shows it.

[`tests/chain/hours.py`](../../../tests/chain/hours.py) makes the first line and the table by the hour for a row of that length.

## The texts

| Plan | SHA-256 | What it is |
|---|---|---|
| [`third-ten-plan-2.txt`](third-ten-plan-2.txt) | c43fbd08dbd568657693b09ef4b74a8f32dcef9368a738bc7819ecdee71535a5 | the plan of this row |
| [`day-plan-3.txt`](day-plan-3.txt) | 76ee74fd42de3a021f7478cac1ae67b4a6d9a3a513df1bf7ec1aa958e39d5afd | the 24 hours, [lost at crash 1,083, after 1,082 held ones](day/README.md) |
| [`day-plan-2.txt`](day-plan-2.txt) | 05b15b5290227448caa5426e4210ef11ba235b3c1ca36d91113fffe8a340ae35 | not played: the build that we want to hand in is a later one |
| [`third-ten-plan.txt`](third-ten-plan.txt) | 1c67f934aac2ea6c52398862a375faaf78732341e58c363aa4f86bde9826b97d | not played |
| [`day-plan.txt`](day-plan.txt) | 6321dabdc57dd8e86007f8c69c6db8bd6227219c8d1840387365fb662ff29938 | not played |

The last two were public on 27 December 2026, 21:12:18 UTC, and named the build 592c7376d606. After that a real server showed a fault of that build: a graphics unit that has to stay off after a crash could get its driver again after a later one. We do
not want to show rows of a build with a fault that we know. By these texts no row could begin before 04:00 UTC on 28 December, and the new ones were public before that. Nothing had been started by them. What the new texts change stands in each of them.

## The files

They are those of [the first ten](../README.md). Beside them: `draws.jsonl` has the ten draws. `server.txt` has what our installer said before the row, and the hashes of our programs. `third-count.txt.xz` is the word of the third counting program.
[`programs.txt`](programs.txt) has the SHA-256 of the files that play and judge. Six of them are newer than on this branch and are not public yet. They become public with the release. Left out are two logs of the server, one packed folder and what virtax says of the machine from `control`: they hold more addresses of our test net than the rest, or print the test's own
program back. `tests/rounds/test_beacon_plans.py` holds this page against the files.
