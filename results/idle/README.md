# Six test servers with nothing to do

23 December 2026, AMD EPYC 4345P, QEMU 8.2.2, servers of `tests/qemu/server.sh` as it was then: 2 processors, 1 GiB, no virtax, `-cpu host,migratable=off,+invtsc`. All six were up at 18:45:23 UTC, and their consoles were read at 19:51:33 UTC, 66 minutes later. Servers 1 to 3 had shadow stacks, 4 to 6 had the kernel argument `nousershstk`.

| Server | Shadow stacks | What its console says after the login prompt |
|---|---|---|
| 1 | yes | 2107 s after its start: init died, the kernel panicked |
| 2 | yes | 3516 s: init died of faults at the end of its stack for calls (`error 44` and `46`), the kernel panicked |
| 3 | yes | 3312 s: init had faults of the same kind, and nothing came after them |
| 4, 5, 6 | no | nothing |

`1.txt` to `6.txt` are the consoles from the login prompt on, with the kernel's arguments before it. Addresses are taken out. Server 1 was started again afterwards, which is not in its file. That 4 to 6 say nothing means that no fault was printed; nobody logged in to them at the end.
