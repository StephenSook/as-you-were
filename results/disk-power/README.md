# Power cuts of virtual servers by their hypervisor, on 24 December 2026

Each cut is a power cut of a virtual server by its hypervisor: `tests/rounds/disk.sh` ends the server's QEMU with SIGKILL. No real server and no real drive lost its power. What the server's Linux had given to its drive by then stays, also what was not flushed, so this is milder than a pulled plug. These rounds cannot see a missing flush. Those of `results/disk-forgets` can. Each order was written and committed before the first cut of its kind. There are two controls: our own build without `/keep` (12 orders), and virtax v0.1.19 with its source unchanged (3 orders).

| Rows | What runs in the virtual server | Cuts | Outcome |
|---|---|---|---|
| `row-1`, `row-2` | our build, with `/keep` | 60 ordered, 60 played | 0 of 58,182 confirmed blocks lost |
| `not-kept-1-to-3`, `not-kept-4-to-12` | control: the same build without `/keep` | 12 ordered, 11 played to their cut | all 11 lost confirmed blocks, 13,631 of 32,155 |
| `unchanged-1-to-2`, `unchanged-3` | control: virtax v0.1.19, its source unchanged | 3 ordered, 2 played to their cut | both lost confirmed blocks, 1,181 of 3,730 |

A block counts as confirmed when the storage server has answered its write and a flush after it, the way a machine's file system waits for them. The server says the newest number on its console at most once in 50 milliseconds, so a few blocks that were confirmed just before the cut are not counted. After the cut the virtual server starts again, and each block that was counted is read and compared with what was written.

That virtax loses such blocks when a server loses its power is how it is meant to work, and its makers say so: docs/LIMITS.md, "What plain virtax confirms".

`count.txt` has the numbers. `count.py` counts them from what the virtual servers wrote and does not use the judge. `load.txt` and `load-unchanged.txt` have the load of the computer under the virtual servers, once in each minute. It was high, so these rounds say nothing about time.

## What went wrong with the test

- **The third round of the control has no cut.** Its test program asked its own storage server a moment before that listened, and ended. The script then stopped the row. Rounds 4 to 12 were played after the other two rows, by the same build and script, in the order that was written down. Round 3 was not played again.
- **The second round of unchanged virtax has no cut.** Its test program waited 10 seconds for the answer to one write and gave up, and the script stopped the row. In that minute the computer under the virtual servers ran out of memory, and its kernel ended the server of another test. That is the likely reason. It is not shown. Round 3 was played afterwards by itself, and round 2 was not played again.
- **The judge was repaired after it had seen these rounds.** It had called round 29 of `row-1` "not shown". The last confirmed number of that round and a line of the shell stood on one line, and the judge left that number out: it expected 1455 blocks, and the server had read 1458, all of them right. Now it reads such a line. Of the other 71 rounds the judge says the same as before. In each folder `verdicts-as-played` is what it said then, and `verdicts` is what it says now. A test compares them, and two more hold that a lost last block is called lost, on such a line too. The raw files are unchanged.

The build and the script of the 72 rounds are those of commit 9527884d4. The three rounds of unchanged virtax have the same script, and the source as it was imported in commit 34a012b4f. Beside it lies the test program of commit 9527884d4 with `unchanged.patch`, which takes out two calls that v0.1.19 does not have.
