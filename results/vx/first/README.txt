The machine's disk did not go on. Everything else of it did.

One crash of a virtual server with virtax installed by its own installer, on 23 December 2026 at 22:21:57 UTC. One
machine made with `vx machine create`, with one processor, 512 MiB, one disk and one port (`vx port allocate`), runs
talk.py. hear.py, on another computer than the server, holds one connection to it. The server's Linux was crashed with
`echo c > /proc/sysrq-trigger`.

heard.txt    what the caller saw: 3.264 s without a word, then the next number on the same connection, none lost. The
             last two lines are from the same connection.
steps.txt    what raise-next did in the second Linux, with the time since the crash
net.json     what raise-net did
monitor.txt  the machine's new monitor. At its end the disk is gone: the storage server that the server's own system
             starts was built before the change by which it takes the disks over, and did not know this machine's.
virtax.txt   virtax's own services in the second Linux. The worker takes the machine back and does not start it.
machine.txt  virtax says that the machine runs, and a command in it gets no answer, because that reads from the disk
console.txt  the server's console from the crash on; its addresses and the hashes of public certificates are taken out,
             and Ubuntu's list of programs with a profile
wake.json    what raise-first saw of the dead Linux
programs.txt the hashes of our programs in it

Counted by hear.py alone, not by the judges of tests/rounds.
