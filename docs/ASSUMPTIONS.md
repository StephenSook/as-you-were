# Assumptions

In work. One line per belief about virtax, the Linux kernel or the hardware, with the test that could show it to be false.

- When two files in `/etc/modprobe.d` set one option of a module, the file with the later name wins, so ours can stand beside virtax's `99-virtax-kvm-amd.conf` without a change to it: `tests/rounds/apic.sh`.
