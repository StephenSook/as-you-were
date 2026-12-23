# What this uses and changes in virtax

In work. One line per virtax function that is called or changed on the path of a crash: file, line, and what breaks without it.

Network after a crash (`raise/net`), changed:

- `Network::open_in_haste`, `worker/network/src/network.rs:343`, is new. It does what `Network::open` does: it makes the devices,
  loads the maps and the packet programs and pins them, once for the worker and once for the ingress node. Only the kernel's
  check of each program waits until something attaches that program. Without it the machines stand still while programs are
  checked that this server attaches nowhere. `Network::open` and all that virtax' own services do stays as it was.

Network after a crash (`raise/net`), called and not changed:

- `virtax-ingress single-node up`, `ingress/bin/src/single_node.rs:255`: makes namespace, veth, addresses, forwarding, rules
  and the hand-over of public ports. Without it nothing from outside reaches the ingress node.
- `Network::tap`, `worker/network/src/network.rs:904`: makes a machine's tap under its name, with its program and its entry.
  Without it the monitor has no card to give the machine.
- `Network::carry`, `worker/network/src/network.rs:1849`: puts the connections of machines back into the maps of the packet
  programs, as virtax does when a machine moves to another server. It works out times again for the clock of this Linux.
- `port_span` and `masquerade_span`, `worker/network/src/single_node.rs:344` and `:357`: the ports for connections to the
  outside, worked out as the worker does. With other ports an answer could arrive on a port that belongs to a caller.

The crash and the kept memory:

- `virtax/worker/kernel/c/main.c`, start and end of the module: call `virtax_still_start` and `virtax_still_end`. Without them the crash path writes down nothing and the server counts as not protected.
- `virtax/worker/kernel/c/page.c`, `virtax_page_new` and `virtax_page_put`: every page of a machine comes from the kept region and goes back to it. Without this a second Linux finds no machine's memory.
- `virtax/worker/kernel/c/store.c`, `virtax_store_offer`, `_lay`, `_set`, `_unzero`, `_take` and `_free`: a page gets its note before it can be found in its layer, and loses it when no layer has it. Without this a page is there and its place is not known.
- `virtax/worker/kernel/zig/write.zig`, `pages`: zeros laid over a page of a layer below are a page of their own, since the shared page of zeros has no note.
- `virtax/worker/kernel/c/fault.c`, `virtax_answer`: a page fault that finds the region full fails (SIGBUS). virtax's own answer would let the fault come again without end.
- `/dev/virtax-control`, request 17 (`keep_status` in `virtax/worker/kernel/zig/Keep.zig`), and `/sys/module/virtax_host/parameters/keep_state`: the second Linux loads the module with the `keep_at`, `keep_size` and `keep_room` of the one that ran, and these say whether it found what that one kept. Without them no machine goes on.
