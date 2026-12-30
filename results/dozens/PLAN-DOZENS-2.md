# Plan: 32 machines on one server once more, with room in the pool

Written on 27 December 2026 after `dozens-1` and before the crash that it is about.

**Why again.** In `dozens-1` all 32 machines came back after the crash, and half a minute later 13 of them stood still for good, because the server's pool had no room left for what they wrote. That round stays counted: 19 of 32 went on. Its pool had 8 GiB, the size that our own test servers have by default, and half of it is held back for new disks. So it answered another question than the one that we had asked. This round asks that one again: how do 32 machines do when the pool has room?

**What is different from `PLAN-DOZENS.md`.** Only these three things:
1. The pool has 64 GiB instead of 8. That is the size in the example that virtax's makers give for a single server. It is a sparse file on the server's drive.
2. A minute after the last round each machine is asked once more on a new connection. It has to answer as the same machine, and for that it reads its disk and writes to it. One that does not is counted as one that did not go on, also when its round had ended well. `dozens-1` did not ask that.
3. What virtax's worker says of new places in the pool is kept beside the round (`places.txt`).

Everything else stands as it is in `PLAN-DOZENS.md` (SHA-256 `1903186168b059f0f6db1156d17563eda7b3ceaa6547f21d3f35c0fca1ee6499`): the release and its archive, the server, the 32 machines, one order to crash for all, both judges for each machine, the memory at four times, the control on virtax alone, what is told, what these rounds cannot say, and what happens when something goes wrong.

**What we expect.** 32 of 32 go on and are there a minute later, and none in the control. The silences are like those of `dozens-1`, 6.7 to 9.4 s, because the disks came back one after the other there and not at once. This is a guess and no bar.

**Order.** The round `dozens-2`, then the control `dozens-plain-2`.
