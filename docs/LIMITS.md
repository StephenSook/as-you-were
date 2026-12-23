# Limits

In work. What this does not do, and what it costs.

- Live logs need Linux RWF_DSYNC, O_TMPFILE, /proc/self/fd and directory sync. Each live layer may hold one extra segment. A write waits if the helper is still filling it.

- A disk that was on its way to another server when the Linux crashed is refused. So is one whose kept answer is missing, damaged, or of another server, local store or boot.

- After a crash and until a worker is back, writes stay on the server's own drive alone. Past the bound of what the log may have outside the pool, virtax slows each write.
