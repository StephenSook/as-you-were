# Does the second Linux have a place at every start?

24 December 2026, AMD EPYC 4345P, QEMU 8.2.2 with its boards q35 and pc, Linux 7.0.0-56-generic of Ubuntu, commit 75e1748a9. At each start Linux puts itself at another place in memory, and on a small server that can be the only free piece that is large enough for the second Linux.

## Starts of Linux alone

`bash tests/qemu/place/starts.sh 20 <folder>`: 20 starts of each kind, without a boot loader and without a system behind it. 1 GiB is kept for the region, 1 GiB for the kept disk, and 2048 MiB are asked for the second Linux: once in one piece, once with the words that `raise/install/place.sh` works out for that server.

| Memory | Board | One piece: starts without a place | What place.sh expects of 100 | Words of place.sh | Starts without a place |
|---|---|---|---|---|---|
| 6 GiB | q35 | 20 of 20 | 100 | 1024 MiB high, 1024 MiB low | 0 of 20 |
| 6 GiB | pc | 4 of 20 | 29 | 512 MiB high, 1536 MiB low | 0 of 20 |
| 7 GiB | q35 | 7 of 20 | 23 | 1472 MiB high, 576 MiB low | 0 of 20 |
| 7 GiB | pc | 3 of 20 | 23 | 960 MiB high, 1088 MiB low | 0 of 20 |
| 8 GiB | q35 | 0 of 20 | 2 | 1792 MiB high, 256 MiB low | 0 of 20 |
| 8 GiB | pc | 0 of 20 | 0 | one piece of 2048 MiB | 0 of 20 |

With one piece 34 of 120 starts had no place, with the words of `place.sh` none of 120. For the 6 GiB servers `place.sh` still expects 6 of 100 without a place, so none in 20 does not say that it cannot happen. `starts.txt` has each start with where Linux and the places were, `sums.txt` what is in the table.

## Restarts of an installed server

`bash tests/qemu/place/restarts.sh <server> 20`: a virtual server with 7 GiB, 4 processors and our installer, started again 20 times. The installer had chosen two pieces, 1440 MiB high and 384 MiB low. After each of the 20 starts the whole place was there and a second Linux waited. `restarts.txt` has them.

From the start of virtax's worker until the second Linux waited it took 5.5 s in the middle and 8.1 s at most. A crash in that time ends every machine. Other work ran on the same computer, so the times from the start of the server (8.8 to 29.0 s) are longer than on a free one.

## A server that starts by UEFI

There Linux does not choose its place by chance when it has `memmap=` on its line, which our installer puts there. A virtual server with 6 GiB, 4 processors and Ubuntu's OVMF 2024.02 was installed from the release archive of commit dffc49451 and started again 12 times. Linux lay at the same address (0x1800000) at all 12, the whole place was there and a second Linux waited. At two starts before the installation it had lain at two other addresses. `uefi.txt` has them.

## A crash with two pieces

`bash tests/qemu/after.sh <server> 5`: that server crashed with a machine on it, in one round. The same start of the machine ran on, and after 5 minutes it still did, no service had failed, and `raise status` said that no other second Linux waits (`after.txt`).

## What this does not show

No real server. No other size than these.
