# A disk is plugged in again while virtax is still letting it go

A machine writes to a disk, and virtax confirms the flush. The disk is unplugged and goes to a machine on another server. Does it have what was confirmed? Not when it was unplugged and plugged in again on its first server just before. That is virtax's own way, with v0.1.20 and v0.1.21 unchanged and with a build of ours. We told virtax on 25 December 2026, with the script of this folder: [issue 2062](https://github.com/boxd-sh/virtax/issues/2062#issuecomment-8069781954).

**What virtax's makers answered** on 26 December 2026 ([their comment](https://github.com/boxd-sh/virtax/issues/2062#issuecomment-8099896374)):

- An unplug alone does not lead to this. Our first text in that issue said that it does. Their own check agrees with our correction, and they closed the issue without a change for it.
- From v0.1.22 on the second plug is refused with `DiskNotLetGo` until the server has let the disk go, into the same machine as into another one. So by their word the way that this page shows is closed there. We did not play v0.1.22. By reading, `replug.sh` ends with 2 there, at that plug.
- One sentence of our comment does not hold. We had written, from reading the code, that no second order to let the disk go comes after the last unplug. They tried it, and one comes. No round here and no number in the tables rests on that sentence.

virtax lets an unplugged disk go in the background. The server writes the rest of the disk to the pool first, and then says that it let go. A plug on the same server is allowed in that time, and the server gets the disk again in the cluster's record. Then the old word arrives and takes the server out of the record. The machine goes on writing to the disk, and the record has no holder for it. After the next unplug another server gets it at once.

Each round with v0.1.20 and with our build, on virtual servers with two workers and one pool:

1. A machine on worker-2 writes 1000 MiB, 256,000 blocks, and flushes. The disk is unplugged.
2. After 0.2 or 8 seconds it is plugged into a second machine on worker-2. That one reads it, writes all blocks again and flushes. The disk is unplugged.
3. It is plugged into a machine on worker-3, which reads each block, and once more 20 seconds later.

| Rounds | Build | Wait before the second plug | What else | Outcome |
|---|---|---|---|---|
| 91, 95, 97, 101 | virtax v0.1.20 | 0.2 s | nothing | 4 of 4 lost confirmed blocks |
| 92, 96, 98, 102 | virtax v0.1.20 | 0.2 s | the storage server of worker-2 is killed right after the last unplug | 4 of 4 lost confirmed blocks |
| 93, 99 and 94, 100 | virtax v0.1.20 | 8 s | nothing, and the same kill | 0 of 4 |
| 103 | virtax v0.1.20 | 0.2 s | the same kill, and 15 s until the plug on worker-3 | 1 of 1 lost confirmed blocks |
| 104 | virtax v0.1.20 | 0.2 s | no kill, and 15 s | nothing lost |
| 105 | virtax v0.1.20 | 8 s | the same kill, and 15 s | nothing lost |
| 111, 112, 113 | ours, f8ffffaf5d80 | 0.2 s | nothing | 3 of 3 lost confirmed blocks |
| 114 | ours, f8ffffaf5d80 | 8 s | nothing | nothing lost |

A round that lost blocks lost between 78,242 and 126,905 of the 256,000. They read as the machine wrote them the time before. No plug and no reading gave an error. `table.txt` has each round.

Without a kill the first server had written the rest to the pool after the 15 seconds (104). A server that took the disk before that does not see it. With a kill the next storage server was told nothing of this disk, and the rest stayed on its drive (103). With 8 seconds between the unplug and the plug the record names the holder, and the other server is refused until the first one is done.

## With virtax v0.1.21

The same steps, but the disk is written again right after the second plug, without a reading before it. In some rounds the second plug is into the same machine instead of a second one. "Old blocks" are those of the 256,000 that read as they were written the time before. Every other block read as it was flushed last, and the reading 20 seconds later was the same.

| Round | Second plug into | After | Script | Old blocks |
|---|---|---|---|---|
| 131 | another machine | 0.2 s | earlier | 78,651 |
| 132 | another machine | 8 s | earlier | 0 |
| 133 | another machine | 0.2 s | earlier | 62,458 |
| 134 | another machine | 8 s | earlier | no result: it ended before the disk was made |
| 135 | another machine | 0.2 s | earlier | 78,422 |
| 136 | another machine | 8 s | earlier | 0 |
| 137, in place of 134 | another machine | 8 s | earlier | 0 |
| 171 | the same machine | 0.2 s | earlier | 126,941 |
| 172 | the same machine | 8 s | earlier | 0 |
| 173 | the same machine | 0.2 s | earlier | no result: it ended before the disk was made |
| 181 | another machine | 0.2 s | this one | 78,443 |
| 182 | the same machine | 0.2 s | this one | 126,986 |
| 183 | another machine | 8 s | this one | 0 |
| 184 | the same machine | 8 s | this one | 0 |
| 185 | the same machine | 0.2 s | this one | 175,500 |
| 186 | another machine | 0.2 s | this one | 78,608 |

So 8 of 8 rounds with 0.2 seconds lost confirmed blocks, and 0 of 6 with 8 seconds.

Four more rounds had a kill of the storage server of worker-2:

- 141, 142 and 143 have no second plug. The disk is written, flushed and unplugged, and the storage server is killed 8 to 14 ms after the unplug was answered. About 400 MB were not in the pool then. The other server was refused for 3.5 to 5.3 seconds, and then all 256,000 blocks were there, 3 of 3 times. So an unplug alone does not lead to this, also with a kill. Our first text in issue 2062 said that it does, and we corrected it there.
- 151 went as the rounds 92, 96, 98 and 102 with v0.1.20, with the reading before the second write: the second plug into another machine after 0.2 seconds, and the kill right after the last unplug. 126,720 old blocks.

## To see it on another cluster

`bash results/disk-replugged/replug.sh <worker> <other worker>` does it with `vx` alone and prints LOST or ALL THERE. With `8` as a third word it is the control. With `same` as a fourth word the second plug is into the same machine. Its head says what it needs, and it takes away what it made. `replug-0.1.21.txt` is what it printed in the rounds 181 to 186. `replug.txt` is what an earlier version of it printed on virtax v0.1.20: LOST with 0.2 seconds, ALL THERE with 8. The rounds 131 to 137 ran with that one too, and 171 to 173 with one that had the same machine for both plugs. All of them do the same to the disk.

## What this does not show

- Real servers. All of these are virtual, on one shared computer, with the pool on NVMe over TCP inside it. Other work of ours ran on that computer beside some of the rounds.
- How often it happens. The wait and the amount were chosen so that it does. An earlier list of 12 rounds with v0.1.20 wrote 512 MiB the second time. In 4 of its 8 quick rounds the disk was without a holder too, and nothing was lost in any (`virtax-0.1.20-earlier.txt`).
- The restart of the storage server with our build. The rounds with a kill ran on v0.1.20 and v0.1.21 only.
- The build that this folder is part of. `f8ffffaf5d80` is an earlier one, and what it does here is virtax's own code, which we did not change.
- What becomes of the disk when the machine on worker-3 writes to it while worker-2 still writes the rest. That was not tried.

## The files

`virtax-0.1.20.txt`, `ours-f8ffffaf5d80.txt` and `virtax-0.1.20-earlier.txt` are what the rounds printed, without the lines that have addresses. `table.txt` is made from the first two: `python3 -I results/disk-replugged/table.py <file>`. "Not in the pool" is the end of the log on worker-2's own drive minus what it has noted as written to the pool, read right after worker-3 had the disk, in 103 to 105 right after the last unplug.

`replug-0.1.21.txt` is what the rounds 181 to 186 printed, without the lines that have addresses and one that has the path of the script. Its first lines are the sha256 of the script, of a program of ours beside it, and of the storage server on each worker.

What the rounds 131 to 173 printed is not in this folder. We keep the two files. Their sha256:

- `988a8fb8e5c7c66c0d31d6175a3ab3e353b9048051e9d6cbfc2c225189f36509` has 131 to 136, 141 to 143 and 151.
- `f1e4ee1a9b43fbec7b2e8f31c27a6fbf8b87ec86272fce22f15b24b1e71a4b18` has 171 to 173 and 137.
