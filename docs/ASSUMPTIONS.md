# Assumptions

In work. One line per belief about virtax, the Linux kernel or the hardware, with the test that could show it to be false.

- virtax alone loses a machine when its server's Linux crashes: the connection is reset and the machine starts from zero. Shown false by: `tests/rounds/plain.sh`, which then ends with 1.
- One panic is like another for what comes after it: a planted one (sysrq) stands for a real fault, and one by an interrupt from outside (NMI) shows that no program of the server is needed. Shown false by: `tests/qemu/servertest.sh`.
- virtax refuses addresses of its own networks, 10.64.0.0/10 and 10.255.0.0/16, for a server. The test servers are in 192.168.88.0/24. Shown false by: an `up` in such a network that comes up.
- virtax's installer goes by the version number alone: a changed program in a release with a known number is left out, and the installer says "already up to date". Each own build therefore gets a version made from its bytes. Shown false by: `tests/qemu/servertest.sh <n> <dir>`.
- A test server that is told of shadow stacks, but not of their saved state (qemu 8.2 with `migratable=off`), dies by itself: programs, or init, end with a fault at a shadow stack. When one program asked for such a stack while another one ran on the same processor, that was so in 5 of 5 servers, and in 0 of 5 each with `nousershstk` or without `migratable=off`. The test servers have both. Which program asks for one in a server with nothing to do is not known. Shown false by: `tests/qemu/servertest.sh`, whose control then stays alive.
- The package kdump-tools takes the second Linux for itself: on each start it loads its own crash kernel into the one place that there is, and after a crash it saves a dump and restarts the server. Next to it, nothing that lived through the crash stays alive. It has to be off (`systemctl mask kdump-tools kdump-tools-dump`). Shown false by: a server made with `--add kdump-tools` that crashes and is not restarted 20 s later.
- Of two `crashkernel=` arguments the last one counts, but one with `,high` loses to any without, wherever it stands. Shown false by: `/sys/kernel/kexec_crash_size` on a server made with `--add kdump-tools --append crashkernel=3G,high` that says more than 512 MiB.
- The witness checks that a Linux boot ID changes on a disk restart. It also compares the shell start ticks and two memory digests, since a new shell can have the same process ID.
- The runner checks that the server reports crash_kexec_post_notifiers off before and after each trial. A missing setting stops the run.
- A direct crash jump needs a fresh Oops or BUG, then a Linux version and that boot's kernel command line with a nonzero elfcorehdr. A process death alone cannot count. The server boot ID must change too.
