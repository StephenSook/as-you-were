# A disk that goes on after a crash: what the storage server gives and needs

The storage server keeps two files for each open disk in the folder `VIRTAX_KEEP_STORAGE`, normally `/keep/storage`. It must exist, private to root (mode 0700), before the server starts, and it must be memory that a crash of the Linux leaves as it is.

`virtax_storage::kept_disk(root: &Path, volume: &str) -> PathBuf` is the disk's folder: the SHA-256 of the volume's name in lowercase hex. In it:

- `answer`: what the worker last answered about the disk, brought up to date before each change is used. Only the storage server reads it.
- `inflight`: the table of open requests that the monitor and the server share.

## Who starts the server after a crash

Before the storage server starts, write the boot id of the Linux that crashed, one line, into `virtax_storage::raised_file(link: &Path) -> PathBuf`: the file `raised` beside the server's link socket. With it the server serves disks from `answer` and asks no worker. It begins to open all of them when it starts, so attach as soon as its socket takes the call: the call waits for the rest. It uses only what was kept by the boot named there, and what a server of its own boot has taken over from it. A file that does not hold a whole boot id ends the server with an error, and nothing kept is touched. So does an `answer` that cannot be read; one that reads and is damaged has its own disk refused, and the others are served. It removes the file when a worker opens the link.

Without it, everything another boot left in the folder is moved to `before` and not used.

Start it as its unit does, in the root of the server's own system, with `/run` and `/keep` as that system will have them:

    VIRTAX_KEEP_STORAGE=/keep/storage virtax-worker storage --config /etc/virtax/storage.toml --blocks /run/virtax/storage/blocks.sock --link /run/virtax/storage/link.sock

The drives of the local store and of the pool must be mounted before. Start it once: when it ends without an error it was told to, and its unit has the disks.

## How the unit takes over

`virtax/worker/storage/systemd/keep.conf` goes to `/etc/systemd/system/virtax-storage.service.d/keep.conf`. It names the kept folder and sets `VIRTAX_STORAGE_TAKES_OVER=1`. The unit itself stays as virtax ships it.

A storage server that keeps disks locks the directory of its local store (`flock`) before it reads anything there, and has the lock until its process has ended. One that finds it locked does this:

- With `VIRTAX_STORAGE_TAKES_OVER=1` it first looks at all it needs that the other one does not write, and opens its pools: the settings, the kept folder with its boot id, each answer and each mark in it, the local store, each pool file or volume. If something is missing or damaged it ends with an error and the other one serves on. systemd starts it again, later each time, up to 60 seconds apart.
- Then it sends one SIGTERM to the process that listens at its `blocks.sock`, if that one has this very store open, waits for the lock, and only then opens the store. The other one stops as virtax stops it: what it took it carries out or leaves open in `inflight`. It pushes nothing if no worker came since the crash.
- Without the variable, or without a kept folder, it ends at once with an error.

The server that the second Linux started is in the control group of the unit. By default systemd ends all that is left in that group when the unit's own process fails, so the drop-in sets `KillMode=process`. `disk-unit.sh` shows both under a real systemd, with a unit that cannot serve until its pool is there.

All of this holds between storage servers of one build. One from before does not know the lock or the change: it opens the same store and fails only when it finds the sockets taken. `raise arm` compares the programs and refuses with "is of another build".

### What this needs from the network

A pool behind the network (NVMe over TCP, or a bucket) is opened when a storage server starts. If its target does not answer, that server ends with an error.

- The server that the second Linux starts needs the network, and a way to each target, before it starts. If it ended for want of them, start it again. Until then its machines wait for their disks. A pool that is a file on the server's own drive needs no network.
- The server of the unit needs them again when it takes over. As long as a target does not answer, it ends as above and the other one serves on. Both are connected to the pool for a moment then, and only the one that has the store writes there.

The monitor sees its disk's link end, attaches again as after every restart of the storage server, and SETs the same table. What was open is done again, and each request is answered once. The file `raised` stays until a worker opens the link of either server, so the second one, too, serves from `answer` before that.

The guest notices that its disk is slow, and nothing else. Requests that are open at the change, and those that it hands over meanwhile, wait in the ring and get no error. The disk is away while the first server ends its threads and the second one reads back what the disks have on this server's drive.

`disk.sh handover` times it: from the moment a machine loses its disk to the moment it has it again, with 32 requests open. Both servers are processes there, without a crash and without systemd. In `results/disk-takeover` the middle of 20 rounds is 141.1 ms and the worst 146.7 ms. The same turn without one repair (`disk-broken/waits-for-word.patch`: each write waited for a push that can begin only after the worker's word) had 5052.2 ms and 5149.2 ms (`results/disk-takeover-waits-for-word`).

A second SIGTERM makes a storage server end at once. No other program may send one during the change.

## What the monitor does

1. A new machine: require INFLIGHT_SHMFD. GET_INFLIGHT_FD with the negotiated queue count and the largest queue size, then SET_INFLIGHT_FD, before any queue is enabled. Save the exact description, the disk's name, capacity, feature bits, queue indices and sizes.
2. After a crash: hold kicks and requests until the disk is attached. Open `inflight` for reading and writing and SET it. Compare capacity, features and each queue with what was saved. Go on without a table never: a queue the table does not cover is refused when it is enabled.
3. Give each ring its saved addresses and call and kick, and the index of its used ring as base. The open requests of all rings are done again in the order in which the disk took them. So none is done, and no ring takes a new one, until each ring that had open requests is enabled. Enable them all without waiting for an answer in between. If a ring is stopped before that, what was open in the enabled ones is done at once. A ring calls its machine once when it runs again, whether there is an answer or not.
4. After a device reset, or for a machine that starts anew: stop every ring, set `inflight` of each descriptor in the table to 0, SET it, then GET a new one and SET that, before any ring is enabled. The storage server cannot see a reset. It knows by the table it is given that nothing in it is open any more, also when that is the table of a crash and the first thing it is given. The number of the monitor's process does not count.
5. GET is refused while a request that the crash left open is not done again and is still marked in the table. The protocol has no answer for that, so the session ends at once, and the storage server's log says why.

## What attach answers

- `UNAVAILABLE`: not now. Try again. The machine runs on, and its requests wait. That is so too when a crash left the disk without what it needs to be served, but it can still be this server's. The message says why.
- `FAILED_PRECONDITION` with reason `virtax.storage.NotServed` and the detail `CannotServe`: this disk is or can be another server's since the crash, or nothing is left that says what its machine has open, and its machine must not go on. The message says why. Trying again changes nothing.

It can also come in the middle of a run: the worker is back after the crash and says that the disk is another server's by now. Then the server closes the disk's link, takes no write of it any more, and answers each new attach in this way. The machine must end then, not wait for its disk.
