# Assumptions

In work. One line per belief about virtax, the Linux kernel or the hardware, with the test that could show it to be false.

- `memremap_pages()` puts the struct pages of the region where it is told to, inside the region, one after the other. Checked at each load (`virtax_keep_structs_lie` in `virtax/worker/kernel/c/keep.c`); without it the region is not used.
- `/sys/firmware/memmap` names as memory (`System RAM`) only what the firmware leaves to Linux, and does so for an area that `memmap=` takes from Linux too. Shown false by: the regions that `virtax/worker/kernel/try/in-vm` wants refused, one with a piece of the firmware's own in it.
- The kernel makes the struct pages of a region all alike, and nothing but it writes there. Shown false by: `kept::every_struct_page_of_the_region_is_as_the_kernel_made_it`, which compares all bytes of each.
- A page of such a region keeps one reference that is the region's own, and `zone_device_data` and `private` of its struct page are ours to use. Shown false by: `kept::` tests of virtax's module (`virtax/worker/kernel/tests/memory/kept.rs`) and a module that does not unload.
- A panic stops all processors with their writes to memory done in order: what a processor wrote before the last write that is seen is there too. Shown false by: a case of `virtax/worker/kernel/try/crash` that finds a damaged table entry or a page with two different notes.
- The memory of the region keeps its bytes from one Linux to the next, and nothing but the module writes there in between. Shown false by: `virtax/worker/kernel/try/crash`, case `one-machine`, which compares all bytes of a machine's pages.
- KVM gives a guest normal, cached memory from the region, in this Linux and in one started after a crash. Shown false by: `virtax/worker/kernel/try/costs`, figures `guest-fill` and `guest-copy`.
- Our module goes through no release of virtax yet: `virtax/release/module-passed` has no line for it, and `virtax/release/build` refuses a module without one. Shown false by: a line there whose source is ours.
