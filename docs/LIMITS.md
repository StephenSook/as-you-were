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
- A Linux that starts after a crash does not use a region that has machines' pages in it for new machines. `keep_anew=1` of the module lays it out anew, and those machines are gone then.
- What a machine's processors held is read out of KVM's own structs. That is only done for builds of the kernel that were tried, by their build ids (`raise/state/src/kernels.rs`), and only on AMD processors. On any other server a machine is not protected, with that reason.
- A machine that has shadow stacks switched on does not go on: virtax's saved state has no place for their pointer. Nor does one that has switched on what it needs to run machines of its own (`EFER.SVME`), has encrypted memory, or counts events with the processor's counters handed through.
- One thing that a machine's vector registers can lose: KVM carries out a vector move to or from a device by itself, in the processor's registers, right after it took them back from memory, and the crash comes before the machine runs again. The record then has them as they were before that one instruction, and nothing in it shows that. No round has hit this.
- If the server stops between an instruction's effect in KVM and KVM's step past it, the guest runs that instruction again: an interrupt to another processor can come twice.
- Counters of events (performance monitoring) go on from the value of their last stop, not from the moment of the crash.
- What a machine wrote to its serial port in the last moment before its monitor or its server ended can be missing from the console. It is never there twice.
- Connections through vsock (`vx run`, `vx ssh` through the console's own channel) end with the monitor. The machine is told so and new ones work.
- A machine is not protected, and its record says why, when it was started by firmware, when one of its disks is a plain file of the server, when its assets cannot be put beside what is kept of it, when its disks' tables do not lie there, or when one of its devices has no place in the record. An arm64 machine is not protected.
- A processor that the crash stopped inside KVM while KVM moved it past a write, or handed it the answers of a string instruction, makes the comeback of that machine a refusal with the reason, not a guess.
- A string instruction on a port of a kept machine is carried out for every element. virtax itself passes on only the first byte.
- The test servers are virtual computers. KVM shows them no AVIC, so what a machine does with AVIC on is not tried by any round on them, only on a real server.
- The test servers have no shadow stacks, neither for programs nor in the kernel line. A real server may have them.
- Live logs need Linux RWF_DSYNC, O_TMPFILE, /proc/self/fd and directory sync. Each live layer may hold one extra segment. A write waits if the helper is still filling it.
- A Linux that starts after a crash finds machines again only when it is the same build of the kernel with the same version of the module, and the region has the same layout. Otherwise it does not use the region and says why. `keep_anew=1` of the module lays it out anew, and those machines are gone then.
- A machine that has a layer with a lost page, a damaged table entry or a file behind it is not brought back; the module names each such region and says why (`Control::refused`). Where a page is lost and nothing says whose it was, no machine is brought back.
- A merged layer names the layers that its pages came from, at most 228. A merge over more is refused (ENOSPC), and the machine runs on over the layers it has.
- The tables have room for 1023 regions of machines' memory and 4095 layers.
- Which pages a machine wrote since its last point is not kept: after a crash all its pages count as written.
