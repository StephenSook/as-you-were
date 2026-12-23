# Limits

In work. What this does not do, and what it costs.

- A machine is refused when it is larger than what the kept region has free at that moment. Several machines together may still be promised more than there is: the page fault of the one that then touches a page too many fails, which ends it, and the others go on.
- While memory is kept, virtax's putting away of untouched pages to a file is off, and the module refuses to switch it on.
- Zeros written over a page of a shared layer take a page of memory; without a kept region they take none.
- A page from the kept region costs more to hand out than one of the kernel's: a first touch took 1.1 times, a copy on write 1.3 times as long, on a busy server where the same code differed by up to 1.5 times. A guest's memory was as fast, also after a crash. `results/module/costs.txt` has every turn.
- The kept region is not in `MemTotal`. How much of it machines can have, and how much is free, says the module (`Control::keep_status`).
- A Linux that starts after a crash does not use a region that has machines' pages in it for new machines. `keep_anew=1` of the module lays it out anew, and those machines are gone then.
