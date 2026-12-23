# What this uses and changes in virtax

In work. One line per virtax function that is called or changed on the path of a crash: file, line, and what breaks without it.

- `virtax/worker/kernel/c/page.c`, `virtax_page_new` and `virtax_page_put`: every page of a machine comes from the kept region and goes back to it. Without this a second Linux finds no machine's memory.
- `virtax/worker/kernel/c/store.c`, `virtax_store_offer`, `_lay`, `_set`, `_unzero`, `_take` and `_free`: a page gets its note before it can be found in its layer, and loses it when no layer has it. Without this a page is there and its place is not known.
- `virtax/worker/kernel/zig/write.zig`, `pages`: zeros laid over a page of a layer below are a page of their own, since the shared page of zeros has no note.
- `virtax/worker/kernel/c/fault.c`, `virtax_answer`: a page fault that finds the region full fails (SIGBUS). virtax's own answer would let the fault come again without end.
- `virtax/worker/kernel/zig/control.zig`, `createRegion` and `putAway`: a machine larger than what is free is refused with both numbers, and putting pages away is not permitted.
