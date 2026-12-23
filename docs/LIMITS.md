# Limits

In work. What this does not do, and what it costs.

- The kept areas and the place of the second Linux are taken from the server for good: nothing else can use that memory. `/keep` is memory too, so it is empty after lost power and is then made again.
- A kept disk that a crash has damaged beyond a simple repair is never made anew by itself, because it may hold the only copy of machines. The server starts, but it is not protected until a person has repaired the disk or thrown it away (`raise/install/keep.sh new`).
- One processor that does not answer the stop within the crash path, and no machine of that server goes on.
- Only cards on the PCI bus are looked at. A card that is passed on to a program (vfio), one that lets other computers write into memory (RDMA), and one whose driver is not on our list make a server not protected.
- With an IOMMU the second Linux goes on with the tables and buffers of the first one, which lie in the first one's memory. Nothing here gives that memory to anybody. Whoever does it later has to leave them out, or a card writes where somebody else is now: `raise old` names them all in the second Linux and takes the bus from each card that has no driver there. It reads the tables of AMD's IOMMU only, and only its older kind of page tables; on any other server with an IOMMU it says that nothing may be given away. The tables for interrupts were never there in a round, because QEMU's IOMMU has none that Linux uses: only a test with made-up tables covers them. The record of each comeback says per card whether such tables held it (`held`) or it could write anywhere (`free`). The rounds with an IOMMU (`IOMMU=amd-iommu tests/rounds/still.sh`) ran with the one that QEMU imitates, not with a real one.
- The second Linux has to be the same build of the kernel as the first.
- A machine is not protected on a server whose processors run the interrupt controllers of the machines themselves (`avic=1` of kvm_amd, `enable_apicv=1` of kvm_intel). virtax's installer switches that on. `raise/install/apic.sh check` says so with the reason, `apic.sh off` switches it off from the next load of KVM on, and virtax's installer then warns at each of its runs that it stayed off.
- No crash dump is saved any more: only one second Linux can be loaded, and a dump tool (kdump-tools, kdump) would load its own or restart the server after ours. `raise/install/dumps.sh off` switches these tools off.
- A server with Secure Boot or a locked kernel is refused.
- A watchdog of a kind that is not on our list, and any that `ipmi_watchdog` drives, makes a server not protected while it runs. For `hpwdt` and `sp5100_tco` we only read their source, there was no such hardware to try. One that the firmware started and that shows as inactive in `/sys/class/watchdog` is not seen.
- The security processor of AMD (encrypted machines, `sev`) is not started in the second Linux. A server where `kvm_amd` has `sev=Y` is not protected until the module is loaded with `sev=0`.
- A machine is refused when it is larger than what the kept region has free at that moment. Several machines together may still be promised more than there is: the page fault of the one that then touches a page too many fails, which ends it, and the others go on.
- While memory is kept, virtax's putting away of untouched pages to a file is off, and the module refuses to switch it on.
- Zeros written over a page of a shared layer take a page of memory; without a kept region they take none.
- A page from the kept region costs more to hand out than one of the kernel's: a first touch took 1.1 times, a copy on write 1.3 times as long, on a busy server where the same code differed by up to 1.5 times. A guest's memory was as fast, also after a crash. `results/module/costs.txt` has every turn.
- The kept region is not in `MemTotal`. How much of it machines can have, and how much is free, says the module (`Control::keep_status`).
- A Linux that starts after a crash finds machines again only when it is the same build of the kernel with the same version of the module, and the region has the same layout. Otherwise it does not use the region and says why. `keep_anew=1` of the module lays it out anew, and those machines are gone then.
- A machine that has a layer with a lost page, a damaged table entry or a file behind it is not brought back; the module names each such region and says why (`Control::refused`). Where a page is lost and nothing says whose it was, no machine is brought back.
- A merged layer names the layers that its pages came from, at most 228. A merge over more is refused (ENOSPC), and the machine runs on over the layers it has.
- The tables have room for 1023 regions of machines' memory and 4095 layers.
- Which pages a machine wrote since its last point is not kept: after a crash all its pages count as written.
- A Linux that starts after a crash does not use a region that has machines' pages in it for new machines. `keep_anew=1` of the module lays it out anew, and those machines are gone then.
- What a machine's processors held is read out of KVM's own structs. That is only done for builds of the kernel that were tried, by their build ids (`raise/state/src/kernels.rs`), and only on AMD processors. On any other server a machine is not protected, with that reason.
- A machine that has shadow stacks switched on does not go on: virtax's saved state has no place for their pointer. Nor does one that has switched on what it needs to run machines of its own (`EFER.SVME`), has encrypted memory, or counts events with the processor's counters handed through.
- One thing that a machine's vector registers can lose: KVM carries out a vector move to or from a device by itself, in the processor's registers, right after it took them back from memory, and the crash comes before the machine runs again. The record then has them as they were before that one instruction, and nothing in it shows that. No round has hit this.
- If the server stops between an instruction's effect in KVM and KVM's step past it, the guest runs that instruction again: an interrupt to another processor can come twice.
- Counters of events (performance monitoring) go on from the value of their last stop, not from the moment of the crash.
- To a machine that comes back after a crash the pause is one step of its clocks forward. What was due in it is due at once. Its programs are not charged for the pause. On a server without a steady time counter, or with `clocksource=kvm-clock` on the machine's kernel line, the program that ran at that moment is, because then the machine's date and its scheduler have one clock. A switch to KVM's clock inside a running machine, by somebody in it or by its own kernel, is not seen: the date of that machine is then behind by the pause.
- After a reset no machine goes on from what a crash wrote down, because the time counter began again and how long the machines stood is not known.
- What a machine wrote to its serial port in the last moment before its monitor or its server ended can be missing from the console. It is never there twice.
- Connections through vsock (`vx run`, `vx ssh` through the console's own channel) end with the monitor. The machine is told so and new ones work.
- A machine is not protected, and its record says why, when it was started by firmware, when one of its disks is a plain file of the server, when its assets cannot be put beside what is kept of it, when its disks' tables do not lie there, when one of its devices has no place in the record, or when the host module's kept region is not in use, for whatever reason. An arm64 machine is not protected.
- A machine is not protected, and its record says why, when it was started by firmware, when one of its disks is a plain file of the server, when its assets cannot be put beside what is kept of it, when its disks' tables do not lie there, or when one of its devices has no place in the record. An arm64 machine is not protected.
- A machine that came back runs before its server's worker can be asked whether it still belongs here. When the answer is no, the machine here ends at once, and what it had answered in between cannot be called back. Only an operator can bring this about, by taking the server out of its cluster or by moving its machines away by force while it was down.
- A processor that the crash stopped inside KVM while KVM moved it past a write, or handed it the answers of a string instruction, makes the comeback of that machine a refusal with the reason, not a guess.
- The stops in the middle of an access (`tests/rounds/stops.sh`) are made by a debugger, which finds a processor's thread only outside KVM. What the new monitor does with a processor that a crash finds inside KVM is tried only by a real crash.
- A string instruction on a port of a kept machine is carried out for every element. virtax itself passes on only the first byte.
- The test servers are virtual computers. KVM shows them no AVIC, so what a machine does with AVIC on is not tried by any round on them, only on a real server.
- The test servers have no shadow stacks, neither for programs nor in the kernel line. A real server may have them. With them, on QEMU 8.2 and an AMD EPYC 4345P, 3 of 3 idle test servers died by themselves within an hour; without them, 0 of 3 did in 2 h 7 min.
- `./try` was run on Ubuntu 24.04 on two computers, both with AMD processors. Intel, another Linux and the desktop version of Ubuntu are not tried. It can install what is missing only where `apt-get` is.
- `./try` shows the control so far: what a crash does to a machine on virtax without our parts.
- The test servers are virtual computers. KVM shows them no AVIC, so what a machine does with AVIC on is not tried by any round on them, only on a real server.
- The test servers have no shadow stacks, neither for programs nor in the kernel line. A real server may have them.
- Live logs need Linux RWF_DSYNC, O_TMPFILE, /proc/self/fd and directory sync. Each live layer may hold one extra segment. A write waits if the helper is still filling it.
- A disk that was on its way to another server when the Linux crashed is refused. So is one whose kept answer is missing, damaged, or of another server, local store or boot.
- Between the crash and the worker's word a disk is served on trust. If an operator gave it to another server meanwhile, what its machine here answered is out, and what it wrote stays on this server's drive alone. A second crash while that word is being written down is the same as one a moment before it came: the disk is served again until the worker repeats it.
- After a crash and until a worker is back, writes stay on the server's own drive alone. Past the bound of what the log may have outside the pool, virtax slows each write.
- The kept areas and the place of the second Linux are taken from the server for good: nothing else can use that memory. `/keep` is memory too, so it is empty after lost power and is then made again.
- A kept disk that a crash has damaged beyond a simple repair is never made anew by itself, because it may hold the only copy of machines. The server starts, but it is not protected until a person has repaired the disk or thrown it away (`raise/install/keep.sh new`).
- One processor that does not answer the stop within the crash path, and no machine of that server goes on.
- Only cards on the PCI bus are looked at. A card that is passed on to a program (vfio), one that lets other computers write into memory (RDMA), and one whose driver is not on our list make a server not protected.
- With an IOMMU the second Linux goes on with the tables and buffers of the first one, which lie in the first one's memory. Nothing here gives that memory to anybody. Whoever does it later has to leave them out, or a card writes where somebody else is now: `raise old` names them all in the second Linux and takes the bus from each card that has no driver there. It reads the tables of AMD's IOMMU only, and only its older kind of page tables; on any other server with an IOMMU it says that nothing may be given away. The tables for interrupts were never there in a round, because QEMU's IOMMU has none that Linux uses: only a test with made-up tables covers them. The record of each comeback says per card whether such tables held it (`held`) or it could write anywhere (`free`). The rounds with an IOMMU (`IOMMU=amd-iommu tests/rounds/still.sh`) ran with the one that QEMU imitates, not with a real one.
- The dead Linux' memory is read only until the second one uses any of it, also when that is a piece that was not to be read. Of the five ways to use that memory, four are seen by their name in `/proc/iomem`. The fifth, a module that maps pages without asking for them, has no name there and needs the mark `/run/raise/given`, which has to be written before the first byte is used.
- The second Linux has to be the same build of the kernel as the first.
- A machine is not protected on a server whose processors run the interrupt controllers of the machines themselves (`avic=1` of kvm_amd, `enable_apicv=1` of kvm_intel). virtax's installer switches that on. `raise/install/apic.sh check` says so with the reason, `apic.sh off` switches it off from the next load of KVM on, and virtax's installer then warns at each of its runs that it stayed off.
- No crash dump is saved any more: only one second Linux can be loaded, and a dump tool (kdump-tools, kdump) would load its own or restart the server after ours. `raise/install/dumps.sh off` switches these tools off.
- A server with Secure Boot or a locked kernel is refused.
- A watchdog of a kind that is not on our list, and any that `ipmi_watchdog` drives, makes a server not protected while it runs. For `hpwdt` and `sp5100_tco` we only read their source, there was no such hardware to try. One that the firmware started and that shows as inactive in `/sys/class/watchdog` is not seen.
- The security processor of AMD (encrypted machines, `sev`) is not started in the second Linux. A server where `kvm_amd` has `sev=Y` is not protected until the module is loaded with `sev=0`.
- Zeros written over a page of a shared layer take a page of memory; without a kept region they take none.
- The image of the second Linux holds virtax's module, and it has to be the very build that runs. After an update of the module the server is not protected until the image is made again and loaded; `raise arm` says so.
- When no machine goes on, the reason is left for the server's own system in `/var/lib/virtax/raised/last.json` (`boot`, the Linux that died, `utc`, `why`), but only when all processors of the dead Linux stopped and no card of its can write any more. A processor that does not answer is therefore named on the console and in `/keep` only, and `/keep` may be gone after a restart. The restart waits 10 s at most for the drive. The file is about the last restart only when its `boot` is the one that ran before.
- A machine that did not come back stays down until a person stops it, which gives up what it had in its memory, and starts it again. It is never started from its disks by itself. When a processor of the Linux that ended did not stop, the server has to be restarted through its firmware as well (`docs/RAISED.md`).
- While the folder of the files in `docs/RAISED.md` does not read, no machine is started on that server, also none that never ran there.
- A machine whose monitor runs on without its socket's file cannot be reached or stopped through virtax. It is named with its process, and a person has to end that.
- Only on x86 does Linux say which loader started it. On arm64 a stop alone never frees a machine whose file says `reset`: a person has to take the file away.
- After a reset, a loss of power or a restart of the server through its firmware, what the machines had in their memory is gone. An ordinary machine starts from its disks again and says so. A machine with the label `recovery=strict` stands still until a person stops and starts it. That is so after a planned restart of the server too: stop such a machine or move it away first.
- A machine that moves to another server no longer says there that it was once started again from its disks.
- An open `vx machine exec` or `vx machine console` ends when the server's Linux ends: the other end of its connection was a program of that Linux. `vx` sends a ping every 5 seconds: it ends with an error at the next one when the server is back, and 20 seconds after an unanswered one when it is not. It says that the machine may run on, and so may what was begun in it. The command in the machine goes on; what it wrote in between cannot be read afterwards.
- A continuous guest without a crash is a control only. The witness checks an honest guest from outside. A party that controls the guest or can rewrite all caller files is outside this test.
- The Linux test harness needs private storage with user extended attributes, process file descriptors and permission to create a network namespace. Setup allows 600 seconds, a whole crash round 300 and shutdown 30. A request that is on its way when the server dies gets 120 seconds. It is given up earlier only for a reset of the connection or for a second look, over a new connection, that shows a new start of the guest. An unverified resource stays in the journal. <!-- not a result: configured deadlines -->
- When the server is proven back and a request got no answer for the whole 120 seconds, the round is a FAIL: guest_silent if a new connection finds nothing either, connection_silent if it finds the same guest. A server that does not come back leaves the round INCOMPLETE. <!-- not a result: configured deadline -->
- A crash counts only if a request of the caller was sent after the order to crash and before the crash was seen. Else it met a silent connection and the round is INCOMPLETE.
- When a crash round passes, and what each file and field of a round means, is in tests/rounds/README.md. The files have schema 4. Older rounds are INCOMPLETE for the judges.
- The caller chooses a word before a round. The guest keeps only a hash of it, in a variable of its shell that no other program gets. A new guest never learns it: each proof uses it without showing it. This shows that a guest lives on, not that the guest is honest.
- A reply of the guest may be 131072 bytes long, and the guest closes a connection on which it heard nothing for 150 seconds. Both have a test just below and just above. The number of processors comes from the guest and has to be the number that the machine was made with. <!-- not a result: configured limits -->
- The console check listens at the host's end of the guest's serial port, through `vx machine console`. What was printed before it listens is lost, so the guest repeats its newest line for 40 seconds. If the caller heard nothing it asks whether the machine is there and listens for one more second, and only then it says FAIL. If it could not listen, the round is INCOMPLETE. <!-- not a result: configured deadlines -->
- virtax keeps no count of the starts of a machine. The guest keeps one on its own disk. A server crash can take that count back on plain virtax, see the next line, so an equal count alone proves nothing. The boot ID and the two secrets in the guest's memory have to be the same too.
- What plain virtax confirms is not yet safe from a crash of its server, and virtax says so: in its page on [writes and flushes](https://docs.virtax.dev/internals/storage#writes-and-flushes) a flush waits for the storage server alone, not for the server's own disk and not for the pool, and a server that loses power may lose what it had not pushed yet, up to 2 GiB of each disk. This is how virtax is meant to work, not a defect. So each crash round counts the confirmed numbers and those that are on the disk afterwards, and names the loss beside the restart of the guest. An orderly restart has to keep them all. <!-- not a result: a limit from virtax's page -->
- In the recorded crash rounds of plain virtax none of the 62, 16 and 62 confirmed numbers was on the disk afterwards. Read this beside the length of the rounds: the crash came less than a second after the first number. Linux writes such data out by itself after about 30 seconds, so a longer round should lose only the newest numbers. No longer round is recorded. <!-- not a result: a default of Linux -->
- test_a_real_disk_that_lost_a_confirmed_number mounts a small filesystem of its own. It needs root, or sudo without a password, and fails without.
- Results of earlier versions of the witness are in results/superseded and count for nothing. The caller's relative times come from the raw clock. A failed recovery has no pause duration. New rounds scan the fresh console even after an error and count platform faults as INVALID.
- The seeded rounds cover one isolated QEMU server. A planted panic on plain virtax is a negative control. Cluster and physical recovery need separate evidence.
- Stock tests use a private, disposable bridge. The database guests accept connections without passwords there. Never attach the bridge to a shared network. The long curl session sends Redis PING commands over one TCP connection.
- No run of the stock database clients is recorded in the present form yet, the old ones are under results/superseded. Stock runs record the parent commit and per-file source hashes. The earlier attempt stopped during a PostgreSQL read. The next attempt checks table existence separately. A fresh read cannot restore an earlier connection.
- The caller uses `vx port` and a second TCP connection opened by the guest. `vx host` connections on ports 80, 443 and 53 end in the ingress process and cannot survive its loss.
- A synchronized write and readback test guest disk progress. They do not test a power failure. A fresh boot can read that disk and still fail the memory check.
- Session, base image and allowlist folders must belong to the caller with mode 0700. Each overlay needs the expected SHA-256 of its base, checked again at creation.
- The comparison uses two sets of measurements on the same plain QEMU server. It measures variation on a shared computer. The warm measurements exclude setup. The guest file test times the write and fsync together. Pipeline replies share a send time. The many-client test sends once per socket before reading.

Test servers:

- The test servers are virtual computers. KVM shows them no AVIC, so what a machine does with AVIC on is not tried by any round on them, only on a real server.
- The test servers have no shadow stacks, neither for programs nor in the kernel line. A real server may have them.

Network after a crash:

- Only a server that runs all of virtax by itself is put back. `raise-net take` refuses a machine in a connected network, a
  server in a fabric, a way to the outside that is not a card itself (a bond, a bridge or a VLAN), and a server that chooses
  its routes by rules of its own (`ip rule`), as many VPN programs make them.
- Connections through `vx host` (ports 80, 443 and 53) end in a program of the dead Linux and are lost. The caller has to
  connect again.
- IPv6 addresses of the card come back with the server's own network service, not before. virtax' packets are IPv4 alone.
- Until the network is back the server sends no reset and no "unreachable" for ports that can be a machine's. If putting it
  back fails, this stays so.
- Of the connections that machines opened to the outside only TCP, UDP and ping over IPv4 are put back. A put-back
  connection is not ended when the server's own address changes later, as the kernel does for others.
- Where the dead kernel's table of connections is damaged, the connections behind that place in the same row are lost and
  counted (`broken` in the answer of `raise-net put`). If the table cannot be read at all, because the server encrypts its
  memory or does not tell its kernel's addresses, the machines go on without those connections.
- A public port, or a net of a machine, that came after the last list of the network is not put back, and neither are its
  connections: nothing that is known says where they may lead. In the running server a new one was in the list 220 ms after
  `vx` was done at the latest (`tests/rounds/follow.sh` with 20 ports and 5 nets on a test server; a little later in one of
  the rounds before, `results/net`). While it is not,
  `raise-net status` says `NOT PROTECTED` with its name. It looks twice and tells what is missing both times.
- A setting of the kernel or of virtax that was changed less than 5 s before the crash comes back as it was before. <!-- not a result: how often it is read -->
- To keep the list takes 0.94 % of one processor while nothing changes.
- Where virtax' maps are full, virtax itself drops the connections that were silent for the longest time, with or without
  a crash. If the second Linux runs a virtax whose maps are smaller, those that have no place are left out and counted
  (`no_room`), and which ones they are is chance.
- virtax' packet programs have tables of 537 MB together, and the second Linux needs them as well. One with 1 GiB had <!-- not a result: a setting of the test -->
  185 MB left after `raise-net put`, with nothing else in it. They are that large however few machines there are, because
  the kernel takes the memory of such a table when it is made, for as many entries as it may ever have: 1,048,576 for the
  connections of nodes (92 MB), and 262,144 each for the nets (25 MB), for three kinds of connections (23 MB each) and for
  when a machine was last heard (21 MB). The worker has these and the ingress node has them once more, because each has a
  network of its own; the ingress node also has a fourth kind of connections (23 MB). Smaller tables would not do: when
  virtax starts, it takes over only tables of its own size, and makes the others anew without what was in them.
- The programs, modules and settings in the image are those of the moment when it was made. After an update of virtax, of
  the kernel or of the server's cards the image has to be made again.
- The dead Linux' memory has to be read before the second one takes any of it for itself. After that `raise-net put` still
  makes the network, but without the connections.
- Live logs need Linux RWF_DSYNC, O_TMPFILE, /proc/self/fd and directory sync. Each live layer may hold one extra segment. A write waits if the helper is still filling it.
- A Linux that starts after a crash finds machines again only when it is the same build of the kernel with the same version of the module, and the region has the same layout. Otherwise it does not use the region and says why. `keep_anew=1` of the module lays it out anew, and those machines are gone then.
- A machine that has a layer with a lost page, a damaged table entry or a file behind it is not brought back; the module names each such region and says why (`Control::refused`). Where a page is lost and nothing says whose it was, no machine is brought back.
- A merged layer names the layers that its pages came from, at most 228. A merge over more is refused (ENOSPC), and the machine runs on over the layers it has.
- The tables have room for 1023 regions of machines' memory and 4095 layers.
- Which pages a machine wrote since its last point is not kept: after a crash all its pages count as written.

- After a crash the storage server does not start while a pool volume is missing, smaller than it was, or, of a file, another one. It says which. systemd starts it again every 2 seconds, so it goes on once the drive is mounted. A file it had never opened before the crash must have the size the configuration names.
- The test servers are virtual computers. KVM shows them no AVIC, so what a machine does with AVIC on is not tried by any round on them, only on a real server.
- The test servers have no shadow stacks, neither for programs nor in the kernel line. A real server may have them.
- A machine without any disk is started as soon as the worker sees it, also when the worker's view of the cluster is still an older one. If it got the label `recovery=strict` in the last moments before the server's Linux ended, and this server had not seen the label yet, it is started again without what it had in its memory.

The crash and the second Linux:

- The kept areas and the place of the second Linux are taken from the server for good: nothing else can use that memory. `/keep` is memory too, so it is empty after lost power and is then made again.
- A kept disk that a crash has damaged beyond a simple repair is never made anew by itself, because it may hold the only copy of machines. The server starts, but it is not protected until a person has repaired the disk or thrown it away (`raise/install/keep.sh new`).
- One processor that does not answer the stop within the crash path, and no machine of that server goes on.
- Only cards on the PCI bus are looked at. A card that is passed on to a program (vfio), one that lets other computers write into memory (RDMA), and one whose driver is not on our list make a server not protected.
- With an IOMMU the second Linux goes on with the tables and buffers of the first one, which lie in the first one's memory. Nothing here gives that memory to anybody. Whoever does it later has to leave them out, or a card writes where somebody else is now: `raise old` names them all in the second Linux and takes the bus from each card that has no driver there. It reads the tables of AMD's IOMMU only, and only its older kind of page tables; on any other server with an IOMMU it says that nothing may be given away. The tables for interrupts were never there in a round, because QEMU's IOMMU has none that Linux uses: only a test with made-up tables covers them. The record of each comeback says per card whether such tables held it (`held`) or it could write anywhere (`free`). The rounds with an IOMMU (`IOMMU=amd-iommu tests/rounds/still.sh`) ran with the one that QEMU imitates, not with a real one.
- The dead Linux' memory is read only until the second one uses any of it, also when that is a piece that was not to be read. Of the five ways to use that memory, four are seen by their name in `/proc/iomem`. The fifth, a module that maps pages without asking for them, has no name there and needs the mark `/run/raise/given`, which has to be written before the first byte is used.
- The second Linux has to be the same build of the kernel as the first.
- A machine is not protected on a server whose processors run the interrupt controllers of the machines themselves (`avic=1` of kvm_amd, `enable_apicv=1` of kvm_intel). virtax's installer switches that on. `raise/install/apic.sh check` says so with the reason, `apic.sh off` switches it off from the next load of KVM on, and virtax's installer then warns at each of its runs that it stayed off.
- No crash dump is saved any more: only one second Linux can be loaded, and a dump tool (kdump-tools, kdump) would load its own or restart the server after ours. `raise/install/dumps.sh off` switches these tools off.
- A server with Secure Boot or a locked kernel is refused.
- A watchdog of a kind that is not on our list, and any that `ipmi_watchdog` drives, makes a server not protected while it runs. For `hpwdt` and `sp5100_tco` we only read their source, there was no such hardware to try. One that the firmware started and that shows as inactive in `/sys/class/watchdog` is not seen.
- The security processor of AMD (encrypted machines, `sev`) is not started in the second Linux. A server where `kvm_amd` has `sev=Y` is not protected until the module is loaded with `sev=0`.
- Zeros written over a page of a shared layer take a page of memory; without a kept region they take none.
- The image of the second Linux holds virtax's module, and it has to be the very build that runs. After an update of the module the server is not protected until the image is made again and loaded; `raise arm` says so.
- When no machine goes on, the reason is left for the server's own system in `/var/lib/virtax/raised/last.json` (`boot`, the Linux that died, `utc`, `why`), but only when all processors of the dead Linux stopped and no card of its can write any more. A processor that does not answer is therefore named on the console and in `/keep` only, and `/keep` may be gone after a restart. The restart waits 10 s at most for the drive. The file is about the last restart only when its `boot` is the one that ran before.
- After a crash the storage server does not start while a pool volume is missing, smaller than it was, or, of a file, another one. It says which. systemd starts it again every 2 seconds, so it goes on once the drive is mounted. A file it had never opened before the crash must have the size the configuration names.
- On a server set up to keep disks through a crash the storage server does not start while `/keep` is not mounted, so virtax runs no machine there until it is.
- While `/keep` is not mounted, virtax's storage server and worker do not start on an installed server, so none of its machines does: the files that say which machines must not be started again would be there. It happens between the installation and the restart that it asks for, after a start without our boot settings, and when the kept disk is damaged. Then a person has to decide (`raise/install/keep.sh`).
