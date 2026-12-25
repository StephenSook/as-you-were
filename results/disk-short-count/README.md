# A disk whose log is shorter than what was answered, asked for twelve times

25 December 2026, 08:22 to 08:29 UTC, AMD EPYC 4345P, QEMU 8.2.2, Linux 7.0.0-56-generic of Ubuntu 24.04, a virtual server with 10496 MiB and 4 processors, installed from the release archive of commit 3862bc7dd (its folder `virtax` is d7497cfb6432). One round, not counted among the others.

Planted: the storage server keeps a count of the batches of writes that it answered. For one of two machines this count was made higher by hand, from 209 to 212. Then the server's Linux was crashed. `prediction.txt` was written before that, after three trials of the same script with an older build.

- Right after the crash the storage server compared the log with the count by itself, and wrote the disk down as refused.
- The machine was started twelve times, and its disk was not opened once: three times after the crash, three times there with the list of refused disks emptied by hand, three times after a usual restart and three times after a restart of the storage server.
- With the list emptied the storage server was asked, compared again and refused. The other nine times the worker refused, because of the list, and did not ask the storage server.
- The reason was shown to a person at five of the twelve (`waiting` in `openings.jsonl`). At the other seven it stood only in the worker's log.
- The machine beside it ran on through the crash. It answered 71 of 71 times from the second Linux on until the usual restart, and 100 of 100 times after it came from its disk.
- The machine and its disk could be stopped and removed.

`judged.txt` has each check, and `openings.jsonl` what was seen at each opening.

## What this does not show

One round on a virtual server. No drive lost a write here: only the count was changed. The script, the program that judged and the server's logs are not in this folder.
