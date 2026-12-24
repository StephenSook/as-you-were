# Do machines go on after a crash while the kept disk is full?

24 December 2026, AMD EPYC 4345P, QEMU 8.2.2, Linux 7.0.0-56-generic of Ubuntu 24.04, a virtual server with 8 GiB and 4 processors, 1 GiB for the region and 1 GiB for the kept disk, installed from the archive of the release of commit dffc49451. Three real machines of virtax with 256 MiB each.

`tests/qemu/full.sh` writes the kept disk full to its last block and then plants a panic. The control does the same without the file `/keep/raise/spare`, which is there to be deleted after a crash.

| Run, each on a server made anew | Crash with the file: machines that went on | Control without it: machines that went on | Checks |
|---|---|---|---|
| `crash-1.txt` | 3 of 3 | 0 of 3 | 14 of 14 |
| `crash-2.txt` | 3 of 3 | 0 of 3 | 14 of 14 |
| `crash-3.txt` | 3 of 3 | 0 of 3 | 14 of 14 |

A machine went on when its own Linux still has the boot id from before the crash. In the control the server starts again, and `last.json` names the reason: no space left on the kept disk.

Each file is what the test said, then the steps of the program that brings the machines back, then the reason of the control.

## What this does not show

The memory of the second Linux did not run out. The test only reads that the monitors of the machines are the last ones the kernel would end. The times in the steps are of a virtual server on a computer that did other work as well.
