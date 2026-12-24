# The kept disk was missing after a start

`/keep` is a disk in memory. A server that is switched on finds that memory empty, and `keep.sh` makes a new file system there. In one such start `/keep` did not come: systemd waited 90 seconds for a link that udev never made, and gave up. The server was then not protected.

This was a fault of `keep.sh` and `keep.mount`, not of the test server. udev looks for the id of a file system when it finds a disk, and watches the disk for changes when it is done with it. When the new file system is written between these two moments, udev does not hear of it.

## How often

Counted from the console of one virtual test server, over five and a half hours on 24 December 2026. `count.py` reads `console.txt.xz` and prints `starts.tsv`. Starts of a second Linux after a crash and starts without kept memory are left out.

| Memory at the start | Starts | `/keep` missing |
|---|---|---|
| Empty, the server was switched on | 29 | 1 |
| No file system of ours yet, the start after an installation | 13 | 0 |
| The file system was there already | 60 | 0 |

This is no rate for a real server. Other programs ran on the same computer, which has 16 processors: its load was 48 in the middle of 34 samples, 11 at the lowest and 121 at the highest. Slow programs make the time between udev's two steps longer.

Whether a server was switched on is read from the age of its clock. In 10^9 cycles, the oldest of the 29 new ones is at 5.1 and the youngest of the others at 23.9. The journal of the last disk covers four of the 102 starts, and what `keep.sh` says there of each fits the table.

## The start in which it was missing

- `journal-missing.txt`: `keep.sh` begins at 8.58 s, udev is up at 9.35 s, the file system is there at 10.49 s
- `journal-next-start.txt`: the next start of the same server, which was good. There the file system was finished before udev was up
- `console-missing.txt`: the whole console of the start in which it was missing. The 90 seconds and what followed are in it

Two kinds of lines are left out of `console-missing.txt` and `console.txt.xz`: the kernel's list of the AppArmor profiles that Ubuntu loads, and the number of the public certificate that it was built with. `count.py` uses neither.

The lines of the two journals were picked out by the words keep, pmem, udev, uuid, came-up and remount. The lines of the kernel and those of systemd have clocks that differ by almost a second.

## Caused on purpose

Five starts, each of a server that was switched off before. `trials/all.txt` has them in the order in which they ran.

| Start | Planted | `/keep` |
|---|---|---|
| 1 | nothing | there |
| 2 | `keep.sh` begins 2 seconds later | there |
| 3 | the same, and udev holds the disk for 6 seconds after it has looked for the id | missing |
| 4 | as 3, and `keep.sh` tells udev at its end that the disk has changed | there |
| 5 | as 3 | missing |

The two plants were a drop-in for `raise-keep.service` with `ExecStartPre=/bin/sleep 2`, and this udev rule in `61-planted.rules`:

    SUBSYSTEM=="block", KERNEL=="pmem0", PROGRAM="/bin/sleep 6"

## What this does not show

- udev itself was not traced. That it looked before the file system was there follows from the order of the lines and from the planted starts.
- Starts 1, 2 and 4 ran once each, and the planted fault twice.
- Start 4 shows one way to repair it. A repair that is made in another way needs starts of its own.
- What virtax and `raise status` said while `/keep` was missing was not written down.
