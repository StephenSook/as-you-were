# Assumptions

In work. One line per belief about virtax, the Linux kernel or the hardware, with the test that could show it to be false.

- The witness checks that a Linux boot ID changes on a disk restart. It also compares the shell start ticks and two memory digests, since a new shell can have the same process ID.
- A program that is bound to one processor and sleeps arms the timer of that processor, not of another. If Linux moved such timers, one healthy processor could hide a dead one. test_dead_timer_of_one_processor plays the dead one.
- The runner checks that the server reports crash_kexec_post_notifiers off before and after each trial. A missing setting stops the run.
- A direct crash jump needs a fresh Oops or BUG, then a Linux version and that boot's kernel command line with a nonzero elfcorehdr. A process death alone cannot count. The server boot ID must change too.
