# Assumptions

In work. One line per belief about virtax, the Linux kernel or the hardware, with the test that could show it to be false.

- `/proc/sys/kernel/bootloader_type` divided by 16 is 13 in a Linux that another Linux started, and never after a start by the firmware: the kernel's own loader writes it (arch/x86/kernel/kexec-bzimage64.c). With another number a machine whose old copy may still run could be freed by a stop. Shown false by: `cat` of that file in the second Linux.
- `/proc/net/unix` lists a socket that a program listens on also when its file is gone, for as long as the program runs in the worker's network namespace. Shown false by: `a_socket_is_found_that_lost_its_file` in `virtax/worker/bin/src/work/raised.rs`.
