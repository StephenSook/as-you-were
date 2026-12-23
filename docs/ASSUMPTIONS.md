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
- `/sys/firmware/memmap` names as memory (`System RAM`) only what the firmware leaves to Linux, and does so for an area that `memmap=` takes from Linux too. Shown false by: the regions that `virtax/worker/kernel/try/in-vm` wants refused, one with a piece of the firmware's own in it.
- The kernel makes the struct pages of a region all alike, and nothing but it writes there. Shown false by: `kept::every_struct_page_of_the_region_is_as_the_kernel_made_it`, which compares all bytes of each.
- A page of such a region keeps one reference that is the region's own, and `zone_device_data` and `private` of its struct page are ours to use. Shown false by: `kept::` tests of virtax's module (`virtax/worker/kernel/tests/memory/kept.rs`) and a module that does not unload.
- The names of KVM's structs, members and functions that `virtax/worker/kernel/c/crash.c` and `raise/state/src/names.rs` list mean what they meant in the kernel builds that were tried (`raise/state/src/kernels.rs`). Their places are read from the running kernel; a name that is gone, and a build that was not tried, is refused. Shown false by: `tests/rounds/state.sh`.
- KVM writes the exit code of a control block only after the guest has run, and no processor sets bit 62 of XCOMP_BV. Both carry a mark of ours from each entry on. Shown false by: `tests/rounds/state.sh`.
- KVM names an access in `kvm_run` before it moves the processor past a write to memory or a string of OUTs, stands on every other access until the next KVM_RUN took the answer, and clears the exit's reason only then (arch/x86/kvm/x86.c). Shown false by: `virtax/worker/vmm/tests/kept.rs`, a byte read twice or a write lost.
- What a processor has written is seen by the next kernel although it was never flushed: a warm start of the second Linux does not throw the caches away. Shown false by: the rounds with a real crash.
- Two disks are the same disk when the name is the same, the size has not shrunk, and the rest of the configuration and every feature the machine knew are there. Shown false by: a disk that was made anew under the same name with the same size.
