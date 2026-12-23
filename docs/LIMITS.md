# Limits

In work. What this does not do, and what it costs.

- What a machine wrote to its serial port in the last moment before its monitor or its server ended can be missing from the console. It is never there twice.
- Connections through vsock (`vx run`, `vx ssh` through the console's own channel) end with the monitor. The machine is told so and new ones work.
- A machine is not protected, and its record says why, when it was started by firmware, when one of its disks is a plain file of the server, when its assets cannot be put beside what is kept of it, when its disks' tables do not lie there, when one of its devices has no place in the record, or when the host module's kept region is not in use, for whatever reason. An arm64 machine is not protected.
- A processor that the crash stopped inside KVM while KVM moved it past a write, or handed it the answers of a string instruction, makes the comeback of that machine a refusal with the reason, not a guess.
- The stops in the middle of an access (`tests/rounds/stops.sh`) are made by a debugger, which finds a processor's thread only outside KVM. What the new monitor does with a processor that a crash finds inside KVM is tried only by a real crash.
- A string instruction on a port of a kept machine is carried out for every element. virtax itself passes on only the first byte.
- The test servers are virtual computers. KVM shows them no AVIC, so what a machine does with AVIC on is not tried by any round on them, only on a real server.
- The test servers have no shadow stacks, neither for programs nor in the kernel line. A real server may have them.
- A machine that did not come back stays down until a person stops it, which gives up what it had in its memory, and starts it again. It is never started from its disks by itself. When a processor of the Linux that ended did not stop, the server has to be restarted through its firmware as well (`docs/RAISED.md`).
- While the folder of the files in `docs/RAISED.md` does not read, no machine is started on that server, also none that never ran there.
- A machine whose monitor runs on without its socket's file cannot be reached or stopped through virtax. It is named with its process, and a person has to end that.
- Only on x86 does Linux say which loader started it. On arm64 a stop alone never frees a machine whose file says `reset`: a person has to take the file away.
- After a reset, a loss of power or a restart of the server through its firmware, what the machines had in their memory is gone. An ordinary machine starts from its disks again and says so. A machine with the label `recovery=strict` stands still until a person stops and starts it. That is so after a planned restart of the server too: stop such a machine or move it away first.
- A machine that moves to another server no longer says there that it was once started again from its disks.
- An open `vx machine exec` or `vx machine console` ends when the server's Linux ends: the other end of its connection was a program of that Linux. `vx` sends a ping every 5 seconds: it ends with an error at the next one when the server is back, and 20 seconds after an unanswered one when it is not. It says that the machine may run on, and so may what was begun in it. The command in the machine goes on; what it wrote in between cannot be read afterwards.
- A machine without any disk is started as soon as the worker sees it, also when the worker's view of the cluster is still an older one. If it got the label `recovery=strict` in the last moments before the server's Linux ended, and this server had not seen the label yet, it is started again without what it had in its memory.
