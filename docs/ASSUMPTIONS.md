# Assumptions

In work. One line per belief about virtax, the Linux kernel or the hardware, with the test that could show it to be false.

- A guest flush alone does not make a buffered log durable. `bash tests/rounds/disk.sh --broken cached-writes written` counts what is missing then.

- Only the storage service may replace or truncate files under VIRTAX_KEEP_STORAGE. The monitor must keep their descriptors private and never resize them.

- While a server holds a disk in the cluster's record (`held`), virtax starts no machine with it elsewhere, and only that server or an operator ends the hold. Read in `cluster/src/apply/place.rs` `to_start` and `cluster/src/apply.rs` `dropped` and `leave`; no round of ours tests it.

- After a crash the places of a disk in the pool are still this server's until the worker says otherwise. Nothing of the disk is pushed, cleaned or given back before that. `until_the_worker_agrees_a_disk_s_places_wait_and_then_it_is_asked_itself` in `keep_tests.rs` tests the wait, not the belief.

- A pool file keeps its inode number and its time of creation from one mount to the next. If not, the storage server refuses its own pool after a crash: every round of `tests/rounds/disk.sh` would end as NOT STARTED.

- The process that listens at `blocks.sock` is the storage server that has the store. `SO_PEERPIDFD` names it, which needs Linux 6.5. If it is another one, the store stays locked and the unit fails after the time that a stop may take. `a_storage_server_takes_over_from_the_one_of_the_comeback_with_writes_open` in `storage/tests/server/handover.rs` runs the usual case.
