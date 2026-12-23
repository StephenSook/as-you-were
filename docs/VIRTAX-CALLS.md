# What this uses and changes in virtax

In work. One line per virtax function that is called or changed on the path of a crash: file, line, and what breaks without it.

- The controls use `virtax/cli/src/storage.rs:637,382` for the boot disk and network, `machine.rs:505,619,859,809` to create, inspect, stop and start the same guest, and `ports.rs:140` for a direct TCP connection.
- Cleanup checks the label and ID before it releases a port or removes a machine, network or disk. See `virtax/cli/src/ports.rs:189,273`, `machine.rs:686,748` and `storage.rs:397,412,707,722`.
- With the prepared guest disk, `virtax/cli/src/storage.rs:653` copies it before the witness writes its marker.
- The outside caller listens with `vx machine console`, `virtax/cli/src/machine.rs:1242`. Without it the round only knows what the guest says that it printed. The line has to hold the number that was just asked for.
- The number of processors that the machine was made with is `shape.cpus` of `vx machine get`, `virtax/cli/src/machine.rs:619`. Without it a guest that lost a processor could leave it out of its answers.
- The disposable PostgreSQL machine uses the image environment option in `virtax/cli/src/words.rs:134-136`. The Redis machine passes its memory-only settings as command arguments in `virtax/cli/src/machine.rs:453-473`.
- The file test transfers a static binary over `vx machine exec --input` (`virtax/cli/src/inside.rs:130-154,221-228`). Its hash is checked in the guest before each execution.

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
