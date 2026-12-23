# Limits

In work. What this does not do, and what it costs.

- The test servers are virtual computers. KVM shows them no AVIC, so what a machine does with AVIC on is not tried by any round on them, only on a real server.
- The test servers have no shadow stacks, neither for programs nor in the kernel line. A real server may have them. With them, on QEMU 8.2 and an AMD EPYC 4345P, init ran into faults in 3 of 3 idle test servers within an hour, and two of them panicked. Without them that was so in 0 of 3: `results/idle`.
- `./try` was run on Ubuntu 24.04 on two computers, both with AMD processors. Intel, another Linux and the desktop version of Ubuntu are not tried. It can install what is missing only where `apt-get` is.
- `./try` takes addresses that this computer does not have and has no way to. It does not see a network that is behind a way wider than a /8, which it takes for the way to the internet.
- `./try` shows the control so far: what a crash does to a machine on virtax without our parts.
