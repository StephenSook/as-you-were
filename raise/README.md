# What is in `raise/`

The programs that take the machines of a server through a crash of its Linux. Begin with [docs/DESIGN.md](../docs/DESIGN.md), then read `first/src/main.rs` and `next/src/main.rs`: that is the way back, from the start of the second Linux to a machine that goes on. The parts, roughly in the order in which they work:

- `install/` sets a server up. `install.sh` sets memory aside, and [docs/INSTALL.md](../docs/INSTALL.md) says how to use it.
- `image/` makes the image of the second Linux.
- `arm/` is the program `raise`. It loads the second Linux, and `raise status` says whether the server is protected.
- `first/` is the first program of the second Linux. It decides whether the machines may go on.
- `next/` brings the machines, their disks and their network back, and starts the server's own system beside them.
- `net/` keeps what the server's network is made of while it runs, and puts it back.
- `dead/` reads the memory of the Linux that died, and `state/` what was written down of its machines' processors.

What had to be changed in virtax itself, its kernel module too, is in `virtax/`, and [docs/VIRTAX-CALLS.md](../docs/VIRTAX-CALLS.md) goes through it.
