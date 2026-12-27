# When the drives work again

Times in seconds after the last tick of the dying kernel, in the second Linux on `server-a`. The root of this server is ext4 on a RAID1 of two NVMe drives, and the RAID was complete before the crash.

| Step | `dv1` | `dv2` |
|---|---|---|
| the driver is loaded, both drives are there | 0.776 | 0.780 |
| the RAID runs, read-only until the first write | 0.807 | 0.809 |
| mounted read-only | 0.810 | 0.813 |
| mounted for writing, the journal is played back | 0.820 | 0.820 |
| the first 4 KiB are written and on the drives (`fsync`) | 0.820 | 0.821 |

Then 1000 more writes of 4 KiB with `fsync`: the middle one took 0.024 ms in both rounds, 99 of 100 were under 0.067 and 0.069 ms, the slowest took 0.078 and 0.086 ms.

**The control.** The first file that was read had the same words as before the crash. The machine went on with exactly the next number (383102 to 383103, 365113 to 365114).

**What it does not show.** A RAID that was not complete. When the kernel dies in the middle of writes, the RAID compares its two drives again; in rounds with that comparison running, 99 of 100 writes were under 2.1 and 2.9 ms (`k2/drive` in `bus-master/ba2` and `ba1`). The numbers are two rounds on one server, not a distribution.
