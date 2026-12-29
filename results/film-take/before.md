# Plan of up to four crashes of a real server for one shot of the film, written down before the first one

**This is a take for the film and no counted series.** No number of any other page counts these crashes, and no share is made from them. This page is public before the first of them.

**What the shot shows:** one terminal, not cut and at real speed. A transaction is open in `psql`. The server under that Postgres crashes. Then the transaction is committed over the same connection.

## The server and the build

- The real server of [`results/rented-9`](../rented-9/before.md), and the same server that asks.
- The build that I hand in: commit 969a6ec051156c0d8bfe14d3482b19eb4f185a34 (a commit of my lab; the release that I publish will name this build by the SHA-256 of its `release.txt`), SHA-256 of its `release.txt` 6753a167ad973368ebf44bce71a041a737b3e9f2afb799915011596063cecbe8.
- One virtual machine with the official image of Postgres, 1 processor and 512 MiB. It is made anew for each take, and no other machine runs. Its port is open to the server that asks and to no other address.

## One take

1. A usual start of the crashing server. Then the machine is made.
2. The server that asks records two views with `script`, as in [`results/rented-11`](../rented-11/before.md): the crashing server's console through the words `Kernel panic|processors of the dead Linux stopped|the network is there|goes on$|went on in a second Linux`, and `psql` (PostgreSQL 16.16, from Ubuntu's own package). `programs/take.py` types there. It has made one table `note` and one view `me` before, and `me` is this connection's own row of `pg_stat_activity`:
   - `BEGIN`, an `INSERT`, and a `SELECT` that shows the row, its transaction, the process of Postgres, when Postgres and this connection began, and the port of the caller
   - after the crash: `COMMIT`, and the same `SELECT`

   The whole console of each take is kept beside it.
3. The crash is ordered as in rented-9, by `echo c > /proc/sysrq-trigger` on processor 1, after `raise status` has said yes and while the transaction is open. The `COMMIT` is typed one second after the order.
4. The recording goes on for about 12 seconds after the last answer.

## How many, and which one is used

- **First a dry run without a crash.** Then at most four crashes: one for practice, and three that may be used. There is no fifth, for no reason.
- **The film uses the first of the three whose recording is fit:** the panic is in the picture, in `events.jsonl` the server's clock and its monotonic clock never move apart by more than 0.05 seconds, and the two recordings are whole.
- **How the machine did is never a reason to leave a take out.** If the machine does not go on in one of them, nothing more is ordered, no take is used, and this page says so at its top.
- **Every take is kept and listed** in `takes.txt`, also the practice and those that broke off: the time of the order, whether the machine went on, whether the recording was fit, and whether the film has it.
- The last order is given before 29 December 2026, 23:00 UTC.

## What is looked at after each take

- `psql` never connected anew: the same process of Postgres, the same begin of the connection and the same port of the caller before and after.
- The row is there after the `COMMIT`, with the transaction number that it had before.
- The start of Postgres is older than the start of the server's new Linux.
- `raise status` says yes again, and the server's console says that it went on with 1 of 1 machines.

## What it does not show

That it always works. The counted series tell how often it was tried and what was lost: [`rented-9`](../rented-9/README.md) and [`rented-10`](../rented-10/README.md).
