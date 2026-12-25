# A disk is plugged in again while virtax is still letting it go

A machine writes to a disk, and virtax confirms the flush. The disk is unplugged and goes to a machine on another server. Does it have what was confirmed? Not when it was unplugged and plugged in again on its first server just before. That is virtax's own way, with v0.1.20 unchanged and with our build.

virtax lets an unplugged disk go in the background. The server writes the rest of the disk to the pool first, and then says that it let go. A plug on the same server is allowed in that time, and the server gets the disk again in the cluster's record. Then the old word arrives and takes the server out of the record. The machine goes on writing to the disk, and the record has no holder for it. After the next unplug another server gets it at once.

Each round, on virtual servers with two workers and one pool:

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

## To see it on another cluster

`bash results/disk-replugged/replug.sh <worker> <other worker>` does it with `vx` alone and prints LOST or ALL THERE. With `8` as a third word it is the control. Its head says what it needs, and it takes away what it made. `replug.txt` is what it printed on virtax v0.1.20: LOST with 0.2 seconds, ALL THERE with 8.

## What this does not show

- Real servers. All of these are virtual, on one shared computer, with the pool on NVMe over TCP inside it.
- How often it happens. The wait and the amount were chosen so that it does. An earlier list of 12 rounds with v0.1.20 wrote 512 MiB the second time. In 4 of its 8 quick rounds the disk was without a holder too, and nothing was lost in any (`virtax-0.1.20-earlier.txt`).
- The restart of the storage server with our build. The rounds with a kill ran on v0.1.20 only.
- What becomes of the disk when the machine on worker-3 writes to it while worker-2 still writes the rest. That was not tried.

## The files

`virtax-0.1.20.txt`, `ours-f8ffffaf5d80.txt` and `virtax-0.1.20-earlier.txt` are what the rounds printed, without the lines that have addresses. `table.txt` is made from the first two: `python3 -I results/disk-replugged/table.py <file>`. "Not in the pool" is the end of the log on worker-2's own drive minus what it has noted as written to the pool, read right after worker-3 had the disk, in 103 to 105 right after the last unplug.
