# Limits

In work. What this does not do, and what it costs.

- The kept areas and the place of the second Linux are taken from the server for good: nothing else can use that memory. `/keep` is memory too, so it is empty after lost power and is then made again.
- One processor that does not answer the stop within the crash path, and no machine of that server goes on.
- Only cards on the PCI bus are looked at. A card that is passed on to a program (vfio), one that lets other computers write into memory (RDMA), and one whose driver is not on our list make a server not protected.
- The second Linux has to be the same build of the kernel as the first.
- A machine is not protected on a server whose processors run the interrupt controllers of the machines themselves (`avic=1` of kvm_amd, `enable_apicv=1` of kvm_intel). virtax's installer switches that on. `raise/install/apic.sh check` says so with the reason, `apic.sh off` switches it off from the next load of KVM on, and virtax's installer then warns at each of its runs that it stayed off.
- Zeros written over a page of a shared layer take a page of memory; without a kept region they take none.
- A Linux that starts after a crash does not use a region that has machines' pages in it for new machines. `keep_anew=1` of the module lays it out anew, and those machines are gone then.
- What a machine's processors held is read out of KVM's own structs. That is only done for builds of the kernel that were tried, by their build ids (`raise/state/src/kernels.rs`), and only on AMD processors. On any other server a machine is not protected, with that reason.
- A machine that has shadow stacks switched on does not go on: virtax's saved state has no place for their pointer. So does one that runs machines of its own, has encrypted memory, or counts events with the processor's counters handed through.
- If the server stops between an instruction's effect in KVM and KVM's step past it, the guest runs that instruction again: an interrupt to another processor can come twice.
- Counters of events (performance monitoring) go on from the value of their last stop, not from the moment of the crash.
