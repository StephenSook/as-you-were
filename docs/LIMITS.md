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
- Zeros written over a page of a shared layer take a page of memory; without a kept region they take none.
- The image of the second Linux holds virtax's module, and it has to be the very build that runs. After an update of the module the server is not protected until the image is made again and loaded; `raise arm` says so.
