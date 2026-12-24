# Reads and writes that were under way when the kernel died

Just before the crash both drives had 2000 reads each and 7000 or 10000 writes, and the other server wrote into this one's memory over the network card (RDMA) as fast as it could. The second Linux then looked for 8 s at the memory where the reads should land. In three rounds it took the "bus master" bit away from every device as its first act. In three it left the bits on: these are the controls.

| Round | IOMMU | Bits | Reads not landed at the first look | of them landed later | The other server's writes failed after | Pages that changed later, card without driver |
|---|---|---|---|---|---|---|
| `uw1` | `iommu=pt` | left on | shows nothing: no order was open | | 12.83 s | 10 |
| `uw2` | `iommu=pt` | taken away | 498 at 721 ms | 0 | 1.35 s | 0 |
| `uw3` | `iommu=pt` | left on | 586 at 717 ms | 0 | 12.77 s | 398 |
| `uw4` | `iommu=pt` | taken away | 542 at 705 ms | 0 | 1.34 s | 0 |
| `uw5` | normal | left on | 910 at 743 ms | 0 | 11.14 s | 6 |
| `uw6` | normal | taken away | 980 at 706 ms | 0 | 1.34 s | 0 |

In all six the machine went on with exactly the next number, and the marks in the rest of the kept memory were whole (`k2/marks.txt`).

**What it shows.** Two things.

1. **The network card of a dead server goes on taking data.** With the bits left on, the other server wrote 1.6 to 2.8 GB/s into the dead server's memory for 11 to 13 s, until the bit was taken away. The card does that by itself, without a processor. With the bits taken away first, the writes failed after 1.34 and 1.35 s.
2. **No read landed late.** What had not landed at the first look, about 0.7 s after the crash, did not land in the 8 s after it, with the bits on or off.

After each round both drives ran for 60 s under full load (4.0 to 4.2 GB/s read, 0.74 to 0.76 GB/s written and read back) without an error and without wrong data. In `uw5` and `uw6` the card ran, too.

**What it does not show.** That taking the bit away protects against a drive: the drives gave no difference between the rounds and their controls. What happened in the first 0.7 s is not seen. In `uw1` the load had ended 1.3 s before the crash, so it counts for the card only.
