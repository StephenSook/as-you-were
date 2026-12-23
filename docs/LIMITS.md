# Limits

In work. What this does not do, and what it costs.

- The test servers are virtual computers. KVM shows them no AVIC, so what a machine does with AVIC on is not tried by any round on them, only on a real server.
- The test servers have no shadow stacks, neither for programs nor in the kernel line. A real server may have them.
- Live logs need Linux RWF_DSYNC, O_TMPFILE, /proc/self/fd and directory sync. Each live layer may hold one extra segment. A write waits if the helper is still filling it.
- A disk that was on its way to another server when the Linux crashed is refused. So is one whose kept answer is missing, damaged, or of another server, local store or boot.
- Between the crash and the worker's word a disk is served on trust. If an operator gave it to another server meanwhile, what its machine here answered is out, and what it wrote stays on this server's drive alone. A second crash while that word is being written down is the same as one a moment before it came: the disk is served again until the worker repeats it.
- After a crash and until a worker is back, writes stay on the server's own drive alone. Past the bound of what the log may have outside the pool, virtax slows each write.
- After a crash the storage server does not start while a pool volume is missing, smaller than it was, or, of a file, another one. It says which. systemd starts it again and again, so it goes on once the drive is mounted. A file it had never opened before the crash must have the size the configuration names.
- On a server set up to keep disks through a crash the storage server does not start while `/keep` is not mounted, or is not memory itself (DAX), so virtax runs no machine there until it is.
- After a crash a disk is refused when its log has fewer batches than its machine was told are written, or when it is not known how many that were. This finds a log that is too short. A batch that was damaged in the middle ends the log there, so it is found too, by its checksum.
- The lost-power rounds (`disk.sh cut-...`) end a virtual server at once. What its Linux had given to the drive by then stays, also what was not flushed yet. A drive that loses what it said is flushed is not tested. Without a kept folder virtax loses confirmed writes in these rounds, as each `cut-...-plain` shows.
- A place in the pool that the cluster grants is used only once the folder `/keep` has it. While that folder cannot be written, a disk gets no new place: its writes stay on the server's own drive, and past the bound of what may wait there virtax slows them. No new disk is opened then.
