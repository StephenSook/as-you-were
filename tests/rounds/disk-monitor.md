# Protected disk handoff

Set VIRTAX_KEEP_STORAGE to an existing private directory, normally /keep/storage.
The table is `virtax_storage::kept_disk(root: &Path, volume: &str) -> PathBuf` joined with `inflight`.
The directory component is the lowercase SHA-256 hex digest of the UTF-8 volume name.

1. Require INFLIGHT_SHMFD. On a new disk, GET_INFLIGHT_FD with the negotiated queue count and largest queue size. Save the exact description, file identity, disk name, capacity, feature bits, queue indices and individual sizes.
2. During restore, hold kicks and requests until the drive is available. Reopen that same table read-write. Never create a replacement or issue GET. Check the kept file identity, size and description. Compare the disk name, capacity, features and each queue against the saved state.
3. Send SET_INFLIGHT_FD before enabling any queue, including on reconnect. Require the backend to acknowledge setup. Refuse any mismatch, missing table or error. The server checks the descriptor against the file on the current mount by device and inode.
4. Give each ring its saved addresses, base, call and kick. Enable only queues covered by the table. The row stride uses the largest queue size. A smaller queue can use its own prefix of that row.
5. Record when the machine runs and when its first disk answer arrives. A missing link must leave disk requests pending.
6. After a device reset, GET gives a new table in place of the one before, if no ring runs. In a server started with VIRTAX_RAISED it is refused until the table that the crash left was given back by SET.
