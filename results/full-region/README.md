# Two machines on a kept region that is too small for both

24 December 2026, AMD EPYC 4345P, QEMU 8.2.2, Linux 7.0.0-56-generic of Ubuntu 24.04. A virtual server with 8 GiB and 4 processors, 1 GiB of it the kept region, installed from the release archive of commit ae4422a79. `tests/qemu/short.sh <server>` ran once without a crash (`short.txt`) and once with one (`short-crash.txt`), each on a new server, and every check was right in both.

virtax makes a machine that is no larger than what is free at that moment, so two machines of 768 MiB get their promise on that region. Then both write 640 MiB and keep them.

- `raise status` says it before anything has gone wrong: "yes, but the kept region is too small for all machines", with what is left and what the machines may still take. Both numbers are those that the kernel module gives.
- When the region is full the machines stand still. virtax shows them as running, and neither answers.
- When one is stopped the other goes on, in the same start as before.
- With a planted panic while both stand still: the second Linux brings both back, they stand still there too, and one goes on in the same start when the other is stopped.

## What this does not show

Two runs, on a virtual server. No device wrote to a page that there was no room for. How long a machine can stand still before its own Linux takes harm was not looked at.
