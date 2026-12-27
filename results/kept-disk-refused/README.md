# A server whose kept disk is refused at its start

24 December 2026, AMD EPYC 4345P, QEMU 8.2.2, Linux 7.0.0-56-generic of Ubuntu 24.04, a virtual server with 8 GiB and 4 processors, installed from the release archive of commit 35828c8be. One run of `bash tests/qemu/refused.sh <server>`: 19 right, 0 failed. `run.txt` has the installation, one restart, and each check. It was written again from the log of that run without its two lines that begin with FACT: the script for restarts gave them for a single restart too, which is no series, and it no longer does.

Planted: the beginning of the file system on the kept disk is gone, so our script refuses the disk at the next start and leaves it as it is.

- virtax starts all the same, on ordinary memory. The usual machine runs, begun anew from its disk, and says that it is not protected. The machine with the label `recovery=strict` does not run, and says why (`strict.txt`).
- `raise status` says no, names the disk and what a person can do, and names the machine (`refused.txt`).
- A crash in that state ends in a usual start. The machine is another start again, and nothing of an earlier one came back. All of the refused disk is as it was.
- When the ordinary memory is full, a further machine is refused by name, or says what it lacks, and the one that runs goes on (`more.txt`).
- After a person has made a new disk both machines run and are kept again (`back.txt`).

## What this does not show

One run on a virtual server. An older build, 1 of whose 19 checks failed, is not in this folder. No other damage than this one: other kinds are in `tests/qemu/install.sh`.
