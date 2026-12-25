# The second series of power cuts of virtual servers whose drives forget what was not flushed, on 25 December 2026

This is `results/disk-forgets` asked again, for a later build. Each cut is a power cut of a virtual server by its hypervisor. No real server and no real drive lost its power. How the drives work, what counts as a confirmed block and what these rounds cannot show is written in the README there, and holds here too.

Each of the 60 cuts had one server, and its disk was read once after the cut. So these rounds say nothing about two servers that are lost one after the other, or about a third one that opens the disk from the pool. docs/LIMITS.md names what can go wrong there.

The orders and the rule are in `orders.txt`. They were committed before the first cut, with the tree that is played, and each order was played once.

| Rows | What runs in the virtual server | Cuts | Outcome |
|---|---|---|---|
| `row-1`, `row-2` | our build | 60 ordered, 60 cut and read | 0 of 328,119 confirmed blocks lost, 0 disks refused |
| `no-flush` | control: our build, its flush left out (`tests/rounds/disk-broken/unflushed.patch`) | 10 ordered, 10 cut | 10 disks refused: the pool had 414 to 3513 batches of the log that the server's drive had not |
| `no-flush-old-drive` | the same control, on drives that lose nothing | 3 ordered, 3 cut and read | 0 of 16,443 confirmed blocks lost |

In 59 of the 60 cuts of our build a drive had writes that were not flushed: the server's own drive in 23, the pool's drive in 58.

## What the control shows

It shows that these rounds see a missing flush. It does not show how much a machine would lose by one. Our storage server refuses a disk when the pool has more of its log than the drive. In the first series the control was told to open such a disk all the same, and it lost confirmed blocks in each of 10 cuts. This build cannot be told so. A batch goes to the pool only after it was written on the drive, so a batch that only the pool has was lost by the drive.

## The drives do what is said of them

The virtual server wrote 2048 sectors with a flush. Elsewhere it wrote 2048 sectors twice without one. Then came the cut, and it read them again:

| Drive | Flushed, and there | Not flushed: the newer content | The older content | Neither |
|---|---|---|---|---|
| `forget` | 2048 of 2048 | 0 | 0 | 2048 |
| `keep` | 2048 of 2048 | 2048 | 0 | 0 |
| `some-7` | 2048 of 2048 | 708 | 775 | 565 |
| `some-8` | 2048 of 2048 | 231 | 241 | 1576 |

## The build

`trees.txt` names it. The folder `virtax/` is the tree d7497cfb643229cd62af2c4aca01148d564e8b75. The result holds for a later commit only if `git rev-parse COMMIT:virtax` says the same.

`count.txt` has the numbers. They are counted from what the virtual servers and the drives wrote, not from the verdicts of the judge: `python3 -I results/disk-forgets/count.py COMMIT results/disk-forgets-2`. `load.txt` has the load of the computer under the virtual servers. It is shared, so these rounds say nothing about time.

## What else ran on the computer

Nothing else was meant to run there, though the rule in `orders.txt` does not ask for that. From about 14:20 to 14:28 UTC other tests of ours ran too, by mistake, beside rounds 17 to 28 of `row-1` and `row-2`. One of them started virtual servers of its own and crashed one. At 14:21 a program wrote 60 MB in small files, and a watcher of the drive's free room was exchanged. By what those who ran them say, none of it touched the files, the virtual servers or the drives of these rounds. No round was played again for it.
