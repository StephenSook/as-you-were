Why the counted rounds were made with 00354d0e3 and not with 22907e04d.

A monitor's socket has a name a moment before anybody listens at it. raise-next gave its orders as soon as the name was
there. In that moment the order is refused, and the machine stayed down. In an earlier crash this happened by chance, and
the only machine of the server was lost. Between the two commits one file of our programs differs, raise/next/src/machines.rs:
since 00354d0e3 raise-next waits until somebody answers at the socket.

Chance does not show whether a repair works, so here the moment is made long on purpose. planted.c is put in front of every
program of the test server (/etc/ld.so.preload). In the second Linux, and there only in a virtax-vmm, listen() waits 200 ms.
Everything else is as in results/vx: a QEMU server with virtax installed by its own installer, a crash by
`echo c > /proc/sysrq-trigger`, two machines, and the judges of tests/rounds at 00354d0e3.

      programs   what became of the machines
old   22907e04d  none goes on: both orders are refused, "Connection refused" (console.txt, the server's console). Then the
                 server starts again by itself, as it does when no machine can go on. FAIL, guest_silent.
new   00354d0e3  both go on, with every confirmed write (steps.txt). PASS, crash_survived.

These two rounds are not counted, and their times mean nothing: the plant takes part of them, and other work ran on the same
computer. In a try before them the plant was a program in the place of virtax-vmm. There was no crash then, because
`raise status` said before it: NOT PROTECTED: /usr/local/bin/virtax-vmm on the drive is of another build.

again.txt has what both judges say of the two today. The files are named as in results/vx/README.txt, and kernel.txt is
without the same lines. In old there is no steps.txt, monitor.txt or storage.txt: they lie in the memory of the second
Linux, and that was gone.
