# Has a server its kept disk after the power was off?

24 December 2026, AMD EPYC 4345P, QEMU 8.2.2, Linux 7.0.0-56-generic of Ubuntu 24.04, a virtual server with 6 GiB and 4 processors, 1 GiB for the region and 1 GiB for the kept disk. After the power was off that memory is empty, so the disk gets a new file system while the server starts. `tests/qemu/cold.sh` ends the virtual server, starts it again, and counts a start only when the log says that a new file system was made.

## The fault, planted

`bash tests/qemu/cold.sh <server> 3 slow`: udev is busy with the disk for 6 s while the file system is made. systemd then mounted nothing on `/keep`, and virtax's storage server did not start.

| Scripts of | Starts | Without the kept disk |
|---|---|---|
| commit 66821538d, before the repair | 3 | 3 |
| commit d6c742e3f, with it | 3 | 0 |
| build 00354d0e3, an older one that waits for every device | 3 | 0 |

`planted.txt` has each start. The first line was measured in two parts, of two starts and of one.

`bash tests/qemu/cold.sh <server> <starts> unnamed`: udev gives the disk no name under `/dev/disk/by-uuid`, as when it is never told of the new file system. The scripts from before the repair waited 90 s for that name.

| Scripts of | Starts | Without the kept disk |
|---|---|---|
| commit 66821538d, before the repair | 2 | 2 |
| commit d6c742e3f, with it | 3 | 0 |

`unnamed.txt` has each start.

## Many starts, nothing planted

`bash tests/qemu/cold.sh <server> 50`, 50 starts in a row, twice. Each start had its kept disk.

| Commit | Installed from | Starts | Without the kept disk | `raise-keep.service`, middle and most | Raw file |
|---|---|---|---|---|---|
| dffc49451 | the archive of its release | 50 | 0 | 1146 ms, 1253 ms | `starts.txt` |
| d6c742e3f | its tree | 50 | 0 | 1118 ms, 2867 ms | `superseded/starts.txt` |

`keep.sh` is the same file in both. The limit of the service is 30 s.

A series before these ended at start 27, because the drive of the computer under the virtual server was full and QEMU held the server still. Its 26 starts all had the disk and are not counted (`not-counted.txt`).

## What this does not show

No real server: there the disk is larger, and other devices are looked at beside it. No start whose memory still has a part of the old content, as after a very short loss of power.
