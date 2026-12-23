# A disk that goes on after a crash: what the storage server gives and needs

The storage server keeps two files for each open disk in the folder `VIRTAX_KEEP_STORAGE`, normally `/keep/storage`. It must exist, private to root (mode 0700), before the server starts, and it must be memory that a crash of the Linux leaves as it is.

`virtax_storage::kept_disk(root: &Path, volume: &str) -> PathBuf` is the disk's folder: the SHA-256 of the volume's name in lowercase hex. In it:

- `answer`: what the worker last answered about the disk, brought up to date before each change is used. Only the storage server reads it.
- `inflight`: the table of open requests that the monitor and the server share.

## Who starts the server after a crash

Before the storage server starts, write the boot id of the Linux that crashed, one line, into `virtax_storage::raised_file(link: &Path) -> PathBuf`: the file `raised` beside the server's link socket. With it the server serves disks from `answer` and asks no worker. It uses only what was kept by the boot named there, and what a server of its own boot has taken over from it. It removes the file when a worker opens the link.

The word `VIRTAX_RAISED` in the server's environment still does the same, for the boot whose files are in the folder. It names no boot, so it cannot tell an older crash from this one, and it will go.

Without either, everything another boot left in the folder is moved to `before` and not used.

## What the monitor does

1. A new machine: require INFLIGHT_SHMFD. GET_INFLIGHT_FD with the negotiated queue count and the largest queue size, then SET_INFLIGHT_FD, before any queue is enabled. Save the exact description, the disk's name, capacity, feature bits, queue indices and sizes.
2. After a crash: hold kicks and requests until the disk is attached. Open `inflight` for reading and writing and SET it. GET is refused until that is done. Compare capacity, features and each queue with what was saved. Go on without a table never: a queue the table does not cover is refused when it is enabled.
3. Give each ring its saved addresses and call and kick, and the index of its used ring as base. No ring takes a new request until each ring that had open requests is enabled and has taken them again.
4. A device reset may ask for a new table by GET once the old one was given back. No ring may run then.

## What attach answers

- `UNAVAILABLE`: not now. Try again.
- `FAILED_PRECONDITION` with reason `virtax.storage.NotServed` and the detail `CannotServe`: this disk is refused after the crash and its machine must not go on. The message says why. Trying again changes nothing.

It can also come in the middle of a run: the worker is back after the crash and says that the disk is another server's by now. Then the server closes the disk's link, takes no write of it any more, and answers each new attach in this way. The machine must end then, not wait for its disk.
