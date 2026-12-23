# Assumptions

In work. One line per belief about virtax, the Linux kernel or the hardware, with the test that could show it to be false.

- Linux puts nothing of its own into an area named by `memmap=`, also not itself at its random place, and finds the same areas again at every start. Shown false by: `tests/qemu/install.sh`.
- In a crash each other processor passes `kdump_nmi_callback`, and the crashing one `kdump_nmi_shootdown_cpus`, before the second Linux starts; ftrace reaches both. Shown false by: `tests/rounds/still.sh`, kinds `whole` and `deaf`.
- A card that has lost its leave to use the bus (bus mastering) writes no more. Shown false by: `tests/rounds/still.sh`, kinds `whole` and `CONTROL-cards`.
- What `/proc/kcore` shows of the place for the second Linux is what will start there. Shown false by: `tests/rounds/still.sh`.
- When two files in `/etc/modprobe.d` set one option of a module, the file with the later name wins, so ours can stand beside virtax's `99-virtax-kvm-amd.conf` without a change to it: `tests/rounds/apic.sh`.
