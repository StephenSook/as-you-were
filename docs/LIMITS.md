# Limits

In work. What this does not do, and what it costs.

- The test servers are virtual computers. KVM shows them no AVIC, so what a machine does with AVIC on is not tried by any round on them, only on a real server.
- The test servers have no shadow stacks, neither for programs nor in the kernel line. A real server may have them.
- A strict machine's frames leave through its monitor and not through the kernel's vhost: each frame is copied once more and costs one system call. What that costs in frames a second is not measured yet.
- The gate of a strict machine has no receiver outside the server yet. A frame's owner number and place end at the tap: one copy, no receiver (`docs/HOLD.md`).
- Nothing opens the gate by itself yet, and no save is tied to it: it is opened by an order that names a place. A machine can stand still for the instant of a save and give its state (`Gate.Still`), but nothing copies that state or the memory anywhere yet.
- A monitor learns that its machines are strict from the setting `VIRTAX_STRICT_OWNER` in its environment, because virtax's worker does not pass a machine's recovery mode yet. The setting goes away when the worker does (`virtax/worker/vmm/src/hold.rs`, `STRICT_OWNER`).
- After two take-overs in a row, a frame that still waited from the first owner is dropped and never sent (`docs/HOLD.md`, owner numbers). TCP sends it again by itself; a UDP datagram or a ping is lost.
- A strict machine has no console, takes no call that runs a program in it (`vx exec`), and no file shared after its start (`docs/HOLD.md`). Connections that it opens itself over vsock are refused by virtax's own device, for every machine.
- The answers of the two calls that start and end a strict machine leave it before a save holds them (`docs/HOLD.md`).
