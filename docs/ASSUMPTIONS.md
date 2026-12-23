# Assumptions

In work. One line per belief about virtax, the Linux kernel or the hardware, with the test that could show it to be false.

- `memremap_pages()` puts the struct pages of the region where it is told to, inside the region, one after the other. Checked at each load (`virtax_keep_structs_lie` in `virtax/worker/kernel/c/keep.c`); without it the region is not used.
- A page of such a region keeps one reference that is the region's own, and `zone_device_data` and `private` of its struct page are ours to use. Shown false by: `kept::` tests of virtax's module (`virtax/worker/kernel/tests/memory/kept.rs`) and a module that does not unload.
