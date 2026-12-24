# What the devices still do after their kernel has died

A second Linux that starts without a restart of the server finds every device as the dead kernel left it. A device with its "bus master" bit on may still write into the server's memory. We asked how often that happens, and whether taking the bit away stops it.

| Round | Server | IOMMU | Bits of the devices without a driver | The machine went on | What changed |
|---|---|---|---|---|---|
| `dm1` | b | normal | on in 4 of 7, taken away after 11 s | 161832 to 161833 | the watch had no room and did not run |
| `dm2` | b | normal | on in 4 of 7, taken away after 10 s | 70449 to 70450 | bit on: 432 of 700846 old pages of the devices in 8.7 s, all by the network card. Bit off: 0 in 8.8 s |
| `dm3` | b | normal | on in 3 of 6, taken away at 2 s | 148409 to 148410 | 0 in 61.2 s, with the card's own driver loaded |
| `dm4` | b | normal | on in 3 of 6, **left on** | 149282 to 149283 | 0 in 61.2 s, with the card's own driver loaded |
| `ba1` | b | normal | on in 7 of 10, taken away as the first act | 458593 to 458594 | not watched |
| `ba2` | b | normal | on in 7 of 10, taken away as the first act | 430997 to 430998 | not watched |
| `ba3` | a | normal | on in 7 of 10, taken away as the first act | 408331 to 408332 | not watched |
| `pt1` | a | `iommu=pt` | on in 4 of 7, **left on for 12 s** | 152882 to 152883 | bit on: 451 pages of 12287 MiB in 9.5 s. Bit off: 0 in 9.8 s |
| `pt2` | a | `iommu=pt` | on in 7 of 10, taken away as the first act | 146700 to 146701 | 0 in 9.5 s, then 0 in 9.8 s |

**What it shows.** The network card went on writing into the memory of the dead kernel. In the normal mode of the IOMMU that was seen only in pages that the card had been given. After the bit was taken away no change was seen. In `ba1` to `ba3` and `pt2` the bits of all devices without a driver were taken away before anything else, and the drives and the card worked again afterwards with their own drivers.

**The control.** `dm2` and `pt1` left the card alone and saw it write. In `dm3`, `dm4`, `pt1` and `pt2` one change was planted in the watched memory, and the watch found it each time.

**What it does not show.** "No change was seen" is not "a device never writes": the longest watch was 61.2 s, and it compares the memory between two looks. In `dm3` and `dm4` nothing changed with the bits on or off, so these two rounds say nothing about the bits. The bridge to the slow devices of the board (LPC) keeps its bit, because this kernel does not take it away.
