# Power cuts of virtual servers whose drives forget what was not flushed, on 24 December 2026

Each cut is a power cut of a virtual server by its hypervisor: `tests/rounds/disk.sh` ends the server's two drives and its QEMU. No real server and no real drive lost its power. The two drives are a program of ours, `tests/rounds/drive.py`. It keeps what is written in its own memory, and puts it into the drive's file only when the server flushes, or at once with a write that asks for that. What was not flushed at the cut is gone, or a chance part of it stays, in any order.

The rounds in `results/disk-power` have a drive that keeps what was not flushed. These here ask what those cannot: does the storage server flush before it confirms?

The orders and the rule are in `orders.txt`. They were committed before the first cut, and each order was played once.

| Rows | What runs in the virtual server | Cuts | Outcome |
|---|---|---|---|
| `row-1`, `row-2` | our build | 60 ordered, 60 cut and read | 0 of 308,190 confirmed blocks lost, 0 disks refused |
| `no-flush`, orders with `-own-end` | control: our build, its flush left out (`tests/rounds/disk-broken/unflushed.patch`) | 10 ordered, 10 cut and read | 10 lost confirmed blocks, 13,951 of 47,786 |
| `no-flush`, the other orders | the same control, its disk opened as usual | 2 ordered | 2 disks refused, 0 lost confirmed blocks |
| `no-flush-old-drive` | the same control, on drives that lose nothing | 3 ordered, 3 cut and read | 0 of 15,301 confirmed blocks lost |

In 59 of the 60 cuts of our build a drive had writes that were not flushed: the server's own drive in 17, the pool's drive in 57.

A block counts as confirmed when the storage server has answered its write and a flush after it, the way a machine's file system waits for them. The server says the newest number on its console at most once in 50 milliseconds, so a few blocks that were confirmed just before the cut are not counted. After the cut the virtual server starts again, and each block that was counted is read and compared with what was written.

With `-own-end` the server is told to open the disk with the log on its own drive. The build of this series could be told so, a later one cannot, so `tests/rounds/disk.sh` has that word no more. Without it our storage server refuses a disk when the pool has more of its log than the drive.

## The drives do what is said of them

The virtual server wrote 2048 sectors with a flush. Elsewhere it wrote 2048 sectors twice without one. Then came the cut, and it read them again:

| Drive | Flushed, and there | Not flushed: the newer content | The older content | Neither |
|---|---|---|---|---|
| `forget` | 2048 of 2048 | 0 | 0 | 2048 |
| `keep` | 2048 of 2048 | 2048 | 0 | 0 |
| `some-7` | 2048 of 2048 | 708 | 775 | 565 |
| `some-8` | 2048 of 2048 | 231 | 241 | 1576 |

## What this does not show

- **Whether the pool is flushed where it has to be.** Each block that is read after the cut is also in the log on the server's own drive. virtax lets that log go only when the drive is short of room, and here it was not. That is read in `engine/room.rs`, not tested.
- **A drive that lies.** This one keeps what it said is flushed. Drives that lose that too were not tested.
- **A real drive.** The program is slow and simple, and it forgets in units of 512 bytes. A flush takes 2 ms on the server's own drive and 50 ms on the pool's.

While the script was written the control showed nothing in 3 of 3 cuts: the server's own files and the pool were on one drive then, and each flush for the pool flushed the server's log too. So the pool has a drive of its own here. Those cuts are not counted.

## The build

`trees.txt` names it. The code under the test is `virtax/worker/storage`, tree 6784838a9e5d. `virtax/worker/vmm` is tree 70613505a0dc. The result holds for a later build in which both trees are the same.

`count.txt` has the numbers. `count.py` counts them from what the virtual servers and the drives wrote, and does not use the judge: `python3 -I results/disk-forgets/count.py COMMIT`. `load.txt` has the load of the computer under the virtual servers. It is shared, so these rounds say nothing about time.
