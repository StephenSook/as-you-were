# Limits

In work. What this does not do, and what it costs.

- The kept areas and the place of the second Linux are taken from the server for good: nothing else can use that memory. `/keep` is memory too, so it is empty after lost power and is then made again.
- One processor that does not answer the stop within the crash path, and no machine of that server goes on.
- Only cards on the PCI bus are looked at. A card that is passed on to a program (vfio), one that lets other computers write into memory (RDMA), and one whose driver is not on our list make a server not protected.
- The second Linux has to be the same build of the kernel as the first.
