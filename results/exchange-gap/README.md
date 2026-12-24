# How long is a server without a second Linux while another one is loaded?

24 December 2026, AMD EPYC 4345P, QEMU 8.2.2, Linux 7.0.0-56-generic of Ubuntu 24.04, a virtual server with 8 GiB and 4 processors, 1 GiB for the region and 1 GiB for the kept disk, installed from the archive of the release of commit dffc49451.

`raise arm` takes out the second Linux that waits and puts another one in its place. Linux has no call that does both in one step, and it frees the old one before it reads the new one. `tests/qemu/exchange.sh` does that 20 times and takes the time from `raise status`, which counts it.

| Exchanges | Without a second Linux, middle | Most | `server.json` said so meanwhile |
|---|---|---|---|
| 20 | 213 ms | 389 ms | 20 of 20 |

`exchanges.txt` has each one. An earlier build on the same virtual server, while the computer under it did more, took 430 ms in the middle and 818 ms at most. Its raw file is not here, so it is not counted.

## What this does not show

No real server. There the image has more drivers in it, so it is larger and takes longer to read. A crash inside this time was not tried: nothing is loaded then, and the server starts as without raise.
