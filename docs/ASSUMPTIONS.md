# Assumptions

In work. One line per belief about virtax, the Linux kernel or the hardware, with the test that could show it to be false.

- The witness checks that a Linux boot ID changes on a disk restart. It also compares the shell start ticks and two memory digests, since a new shell can have the same process ID.
- A program that is bound to one processor and sleeps arms the timer of that processor, not of another. If Linux moved such timers, one healthy processor could hide a dead one. test_dead_timer_of_one_processor plays the dead one.
- A read with O_DIRECT shows what the disk holds and not what Linux still has in its memory. If it did not, a disk that lost confirmed writes would pass after a takeover, because the guest's memory is alive then. test_a_real_disk_that_lost_a_confirmed_number wipes a block below ext4 and has to see it.
- Only a Linux that a crash started has /proc/vmcore and `elfcorehdr` among its arguments. The round notes its release, its build and its boot ID, and the release has to be the one that the console shows. A server that only started again is no second Linux.
- A server inside a server can die by itself when the processor's shadow stacks are on. So a round runs only on a server that was started with `nousershstk`, and the forms of such a death on the console make a round INVALID. test_invalid holds six of them, and the ordinary error codes that are none.
- The runner checks that the server reports crash_kexec_post_notifiers off before and after each trial. A missing setting stops the run.
- A direct crash jump needs a fresh Oops or BUG, then a Linux version and that boot's kernel command line with a nonzero elfcorehdr. A process death alone cannot count. The server boot ID must change too.
