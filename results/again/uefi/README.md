# A server with UEFI: three Linuxes in a row, and the 16 zeros that Linux writes

One round of `tests/rounds/still.sh`, kind `again` with `UEFI`, on 26 December 2026 at 13:02 UTC, on a virtual server with 4 processors.
It is a trial and no series, and it was played once. No machine ran in it: a stand-in filled the kept memory.

**What was asked.** Linux writes 16 zeros into ordinary memory at its start when the server has UEFI, at an address that the server's
first Linux had been told. Does `raise grow` keep that page away from everything, and does Linux really write there?

**What came.** The second Linux gave that page to no program, and the test filled it. The third Linux found 16 zeros there, and the rest
of the page as it had been filled. Nothing in the kept memory or in `/keep` had been written over. Both crashes were as they had to be,
by `tests/rounds/still/count.py`.

The Linuxes of this round, build `53ff6ed174`, had nothing on their line that keeps them from writing. A later build has, and wrote no zeros in
[two rounds](../../zeros-at-the-start/README.md).

**What did not come.** When both crashes were over and judged, the test restarted the server, and it hung: its first processor ran in
memory that holds no program, and the firmware never began. We ended that by hand at 13:10:47, with a reset through QEMU, and then the
server started as usual. We think that it comes from the virtual server and have not shown it. So this round says nothing about a
restart after two crashes, and no real server with UEFI was restarted at that point either.

| File | What is in it |
|---|---|
| `row/twice-1` | the first crash, and what the second Linux found |
| `row/again-1` | the second crash; `further.txt` is what the second Linux said before it, `third.txt` what the third one found |
| `row/where.txt` | the kernel, the processor and the kind of server |
| `row/SHA256SUMS` | of the files as they are here |
| `hang.txt` | the state of the first processor while the server hung, and the time of the reset by hand |

Taken out of both consoles: one word, the name of an application in Ubuntu's own list of AppArmor profiles, because our check of what
goes into this repository refuses it. `(name)` stands there now.

`python3 -I tests/rounds/still/count.py results/again/uefi/row/*-1` judges it again.
