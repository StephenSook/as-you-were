# Assumptions

In work. One line per belief about virtax, the Linux kernel or the hardware, with the test that could show it to be false.

- A guest flush alone does not make a buffered log durable. Run `bash tests/rounds/disk.sh plain` on the revision with the control alone to count the missing blocks.

- Only the storage service may replace or truncate files under VIRTAX_KEEP_STORAGE. The monitor must keep their descriptors private and never resize them.

- After a crash the places of a disk in the pool are still this server's until the worker says otherwise. Nothing of the disk is pushed, cleaned or given back before that. `until_the_worker_agrees_a_disk_s_places_wait_and_then_it_is_asked_itself` in `keep_tests.rs` tests the wait, not the belief.
