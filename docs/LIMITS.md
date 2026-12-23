# Limits

In work. What this does not do, and what it costs.

Test servers:

- The test servers are virtual computers. KVM shows them no AVIC, so what a machine does with AVIC on is not tried by any round on them, only on a real server.
- The test servers have no shadow stacks, neither for programs nor in the kernel line. A real server may have them.

Network after a crash:

- Only a server that runs all of virtax by itself is put back. `raise-net take` refuses a machine in a connected network, a
  server in a fabric, a way to the outside that is not a card itself (a bond, a bridge or a VLAN), and a server that chooses
  its routes by rules of its own (`ip rule`), as many VPN programs make them.
- Connections through `vx host` (ports 80, 443 and 53) end in a program of the dead Linux and are lost. The caller has to
  connect again.
- IPv6 addresses of the card come back with the server's own network service, not before. virtax' packets are IPv4 alone.
- Until the network is back the server sends no reset and no "unreachable" for ports that can be a machine's. If putting it
  back fails, this stays so.
- Of the connections that machines opened to the outside only TCP, UDP and ping over IPv4 are put back. A put-back
  connection is not ended when the server's own address changes later, as the kernel does for others.
- Where the dead kernel's table of connections is damaged, the connections behind that place in the same row are lost and
  counted (`broken` in the answer of `raise-net put`). If the table cannot be read at all, because the server encrypts its
  memory or does not tell its kernel's addresses, the machines go on without those connections.
- A caller's connection through a public port that was given out after the last `raise-net take` is not put back: nothing
  that is known says where it may lead.
- Where virtax' maps are full, virtax itself drops the connections that were silent for the longest time, with or without
  a crash. If the second Linux runs a virtax whose maps are smaller, those that have no place are left out and counted
  (`no_room`), and which ones they are is chance.
- The dead Linux' memory has to be read before the second one takes any of it for itself. After that `raise-net put` still
  makes the network, but without the connections.
