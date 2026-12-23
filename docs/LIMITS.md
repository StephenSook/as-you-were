# Limits

In work. What this does not do, and what it costs.

- The test servers are virtual computers. KVM shows them no AVIC, so what a machine does with AVIC on is not tried by any round on them, only on a real server.
- The test servers have no shadow stacks, neither for programs nor in the kernel line. A real server may have them.
- A machine that did not come back stays down until a person stops it, which gives up what it had in its memory, and starts it again. It is never started from its disks by itself. When a processor of the Linux that ended did not stop, the server has to be restarted through its firmware as well (`docs/RAISED.md`).
- While the folder of the files in `docs/RAISED.md` does not read, no machine is started on that server, also none that never ran there.
- A machine whose monitor runs on without its socket's file cannot be reached or stopped through virtax. It is named with its process, and a person has to end that.
- Only on x86 does Linux say which loader started it. On arm64 a stop alone never frees a machine whose file says `reset`: a person has to take the file away.
- After a reset, a loss of power or a restart of the server through its firmware, what the machines had in their memory is gone. An ordinary machine starts from its disks again and says so. A machine with the label `recovery=strict` stands still until a person stops and starts it. That is so after a planned restart of the server too: stop such a machine or move it away first.
- A machine that moves to another server no longer says there that it was once started again from its disks.
- An open `vx machine exec` or `vx machine console` ends when the server's Linux ends: the other end of its connection was a program of that Linux. `vx` sends a ping every 5 seconds: it ends with an error at the next one when the server is back, and 20 seconds after an unanswered one when it is not. It says that the machine may run on, and so may what was begun in it. The command in the machine goes on; what it wrote in between cannot be read afterwards.
