# Limits

In work. What this does not do, and what it costs.

- A machine is refused when it is larger than what the kept region has free at that moment. Several machines together may still be promised more than there is: the page fault of the one that then touches a page too many fails, which ends it, and the others go on.
- While memory is kept, virtax's putting away of untouched pages to a file is off, and the module refuses to switch it on. A worker whose settings have `[own] put_away` does not start then ("the host module does not put memory away").
- Zeros written over a page of a shared layer take a page of memory; without a kept region they take none.
- A page from the kept region costs more to hand out than one of the kernel's: a first touch took 1.108 times, a copy on write 1.311 times as long, on a busy server where the same code differed by up to 1.54 times. A guest's memory was as fast, also after a crash. `results/module/costs.txt` has every turn.
- The kept region is not in `MemTotal`. How much of it machines can have, and how much is free, says the module (`Control::keep_status`).
- A Linux that starts after a crash finds machines again only when it is the same build of the kernel with the same version of the module, and the region has the same layout. Otherwise it does not use the region and says why. `keep_anew=1` of the module lays it out anew, and those machines are gone then.
- A machine that has a layer with a lost page, a damaged table entry or a file behind it is not brought back; the module names each such region and says why (`Control::refused`). Where a page is lost and nothing says whose it was, no machine is brought back. The same holds where a second Linux stopped while it was finding the machines and a note was damaged before the third one looks.
- A page that was on its way into a machine at the crash, and that nothing says yet whose it is, is free after it. Its bytes are cleared before anyone gets it, like those of every free page.
- A device that was given a page of a machine to write into (a pinned page) could still write into it after the page was made part of a point and copied: that write would be in the point and not in the machine. The module does not look for this. virtax pauses the machine and saves its devices before it makes a point (`virtax/worker/bin/src/work.rs`, `pause`, `save` and `freeze`), and what its disks and network cards bring is written by a processor: vhost-net copies received frames into the machine, and its way without a copy (`experimental_zcopytx`, 0 on the kernel tried) only reads a machine's memory.
- A merged layer names the layers that its pages came from, at most 228. Pages that no other layer has take the merged layer's own number, so one machine alone never comes there: 1,500 merges, one after the other, in `kept::points_are_merged_without_end`. A machine that shares pages with others from more than 228 layers does. That merge is refused (ENOSPC), and the machine runs on over the layers it has.
- A stray write that sets a page's count of layers to 0, and leaves its note and its place in the struct page as they were, is not noticed: so looks a page on its way into a layer or out of it. The page is then missing where it was, and the machine finds there what a layer below has, or zeros.
- The tables have room for 1023 regions of machines' memory and 4095 layers.
- Which pages a machine wrote since its last point is not kept: after a crash all its pages count as written.
- The test servers are virtual computers. KVM shows them no AVIC, so what a machine does with AVIC on is not tried by any round on them, only on a real server.
- The test servers have no shadow stacks, neither for programs nor in the kernel line. A real server may have them.
