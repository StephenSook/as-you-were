# Limits

In work. What this does not do, and what it costs.

- The test servers are virtual computers. KVM shows them no AVIC, so what a machine does with AVIC on is not tried by any round on them, only on a real server.
- The test servers have no shadow stacks, neither for programs nor in the kernel line. A real server may have them. With them, on QEMU 8.2 and an AMD EPYC 4345P, 3 of 3 idle test servers died by themselves within an hour; without them, 0 of 3 did in 2 h 7 min.
- `./try` was run on Ubuntu 24.04 on two computers, both with AMD processors. Intel, another Linux and the desktop version of Ubuntu are not tried. It can install what is missing only where `apt-get` is.
- `./try` shows the control so far: what a crash does to a machine on virtax without our parts.
