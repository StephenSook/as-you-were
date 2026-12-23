# Limits

In work. What this does not do, and what it costs.

- What a machine wrote to its serial port in the last moment before its monitor or its server ended can be missing from the console. It is never there twice.
- Connections through vsock (`vx run`, `vx ssh` through the console's own channel) end with the monitor. The machine is told so and new ones work.
- A machine is not protected, and its record says why, when it was started by firmware, when one of its disks is a plain file of the server, when its assets cannot be put beside what is kept of it, when its disks' tables do not lie there, or when one of its devices has no place in the record. An arm64 machine is not protected.
- A machine that came back runs before its server's worker can be asked whether it still belongs here. When the answer is no, the machine here ends at once, and what it had answered in between cannot be called back. Only an operator can bring this about, by taking the server out of its cluster or by moving its machines away by force while it was down.
- A file that a machine is started from, and that lies on the kept file system already under the hash of its content, is not read at the start. When it holds something else, that is found at the comeback, which is then refused with the reason.
- A machine that came back and restarts itself before its storage server is there again, a matter of seconds, can get no table for its disk then: the storage server waits for the requests of the machine that is gone. Its disk is there again after a stop and a start.
- A processor that the crash stopped inside KVM while KVM moved it past a write, or handed it the answers of a string instruction, makes the comeback of that machine a refusal with the reason, not a guess.
- The stops in the middle of an access (`tests/rounds/stops.sh`) are made by a debugger, which finds a processor's thread only outside KVM. What the new monitor does with a processor that a crash finds inside KVM is tried only by a real crash.
- A string instruction on a port of a kept machine is carried out for every element. virtax itself passes on only the first byte.
- The test servers are virtual computers. KVM shows them no AVIC, so what a machine does with AVIC on is not tried by any round on them, only on a real server.
- The test servers have no shadow stacks, neither for programs nor in the kernel line. A real server may have them.
