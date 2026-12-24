# A kernel that hangs and does not panic

One processor of the server stops with its interrupts off and never comes back. The kernel's own watchdog (set to 1 s here) finds it, ends the kernel, and the second Linux starts.

| Round | Processors of the machine | Went on | From the save of the machine to its next number |
|---|---|---|---|
| `hl1` | 2 | 136687 to 136688 | 961 ms |
| `hl2` | 1 | 125609 to 125610 | 1180 ms |
| `hl3` | 2 | 146269 to 146270 | 783 ms |
| `hl4` | 1 | 183163 to 183164 | 926 ms |
| `hl5` | 2 | 149597 to 149598 | 732 ms |

**What it shows.** 5 of 5 on `server-b`.

**What it does not show.** The time from the hang until the watchdog found it is not in the last column: the machine is saved only then. With the kernel's usual setting of 10 s it takes longer. There is no round here in which the watchdog was off.
