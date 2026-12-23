# Assumptions

In work. One line per belief about virtax, the Linux kernel or the hardware, with the test that could show it to be false.

- Linux puts nothing of its own into an area named by `memmap=`, also not itself at its random place, and finds the same areas again at every start. Shown false by: `tests/qemu/install.sh`.
- In a crash each other processor passes `kdump_nmi_callback`, and the crashing one `kdump_nmi_shootdown_cpus`, before the second Linux starts; ftrace reaches both. Shown false by: `tests/rounds/still.sh`, kinds `whole` and `deaf`.
- A card that has lost its leave to use the bus (bus mastering) writes no more. Shown false by: `tests/rounds/still.sh`, kinds `whole` and `CONTROL-cards`.
- What `/proc/kcore` shows of the place for the second Linux is what will start there. Shown false by: `tests/rounds/still.sh`.
- When two files in `/etc/modprobe.d` set one option of a module, the file with the later name wins, so ours can stand beside virtax's `99-virtax-kvm-amd.conf` without a change to it: `tests/rounds/apic.sh`.
- KVM offers the same processor in both Linuxes when it is loaded with the same settings and the kernel line has the same switches. The first program compares it at each comeback: CPUID, the registers that KVM saves, and their values, the microcode's number among them. Shown false by: `tests/rounds/still.sh`, kinds `switches` and `other`.
- A watchdog that runs is stopped or wound by its own driver when that loads (i6300esb, iTCO_wdt). Shown false by: `tests/rounds/still.sh`, kinds `watchdog` and `CONTROL-watchdog`.
- `memremap_pages()` puts the struct pages of the region where it is told to, inside the region, one after the other. Checked at each load (`virtax_keep_structs_lie` in `virtax/worker/kernel/c/keep.c`); without it the region is not used.
- A page of such a region keeps one reference that is the region's own, and `zone_device_data` and `private` of its struct page are ours to use. Shown false by: `kept::` tests of virtax's module (`virtax/worker/kernel/tests/memory/kept.rs`) and a module that does not unload.
- `/proc/vmcore` has all memory of the dead Linux, and the notes in it (`phys_base`, `init_top_pgt`, `pgtable_l5_enabled`) lead to its page tables, so each of its own addresses can be read. Shown false by: `tests/rounds/still.sh`, kind `old`.
- The registers of AMD's IOMMU name everything that it reads or writes by itself: the table of devices, the ring of commands, its logs, and through the table all page tables and tables for interrupts. Shown false by: the kernel's own words in kind `old` of `tests/rounds/still.sh`, which name what it uses again.
- The storage server uses what a crashed Linux kept in `/keep/storage` only when `/run/virtax/storage/raised` names the boot that `/keep/storage/life` names. The first program writes it, with the boot id that the loader put on the kernel line of the second Linux before the crash. Shown false by: `tests/rounds/still.sh`, kinds `old` and `disks`, with a stand-in for that server.
