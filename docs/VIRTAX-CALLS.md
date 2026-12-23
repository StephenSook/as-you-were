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
