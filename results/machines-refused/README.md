# Machines that virtax or my module refuses, played on virtual servers

27 December 2026, AMD EPYC 4345P, QEMU 8.2.2, virtual servers with Linux 7.0.0-56-generic of Ubuntu 24.04, installed from the release archive of commit cacfb9306, a lab commit, not public under this id ([its id here](../../docs/COMMITS.md)). Two plays in one turn, after a trial of crashes one after the other that is not in this folder. They count for no number.

- `fewer.txt` is what `tests/qemu/fewer.sh` said, as it said it, but for one carriage return that ssh wrote at the end of a line, which is taken out. `ready.txt` is how its server was made ready, and `journal.txt` is what raise-first wrote in that server's journal, with the list of its starts.
- `refused.txt` is what the second play said, as it said it. It ran on the three servers of the trial, after their crashes, while they had no machine.
- `expected.txt` is what I wrote down before the turn. Its points 2 and 3 are these two plays. A correction of point 1 was added before the turn began, and the first text stayed.

## 1. One processor less after a crash (fewer.sh): as it has to be

A virtual server with four processors and a region of 1 GiB. The panic came on processor 3, and not on the one that the server started with.

- Before the crash virtax counted four processors, and a machine with four got its place.
- That machine went on in a second Linux with all of its processors. The second Linux ran on three, and virtax counted three. `journal.txt` says "3 of 4 processors run".
- A new machine with four was refused: "no worker has room for the machine". One with three ran.
- After the restart virtax counted four again and took a machine with four.

## 2. A machine that may grow, refused by my module (refused.txt): as I had read it

Two workers with a region of 3 GiB each. worker-2 got a machine of 768 MiB that wrote about 600 MiB, and worker-3 one of 896 MiB that wrote nothing. So virtax had given less of worker-2, and worker-2 had less of its region left: 2281 MiB against 2885 MiB.

- A machine of 512 MiB that may grow to 2560 MiB (`--most-memory`), with no worker named: virtax put it on worker-2, and my module refused it there: "the machine's memory is 2684354560 bytes and the kept region has 2392113152 free".
- The worker tried four times, at 04:27:54 UTC and 5, 30 and 120 s after the try before. Then it wrote "the machine is left as it is after failing this many times in a row, until what is wanted of it changes". virtax did not move the machine to the other worker in the four and a half minutes that I looked.
- Stopped and started again as it was, the machine went to worker-2 again, and it was refused again.
- A machine of 512 MiB that may not grow ran on worker-3, and so did one that may grow to 2560 MiB when worker-3 was named for it.
- After this, machines of 512 MiB were made on worker-3, which virtax counts as 2988 MiB: five got a place, and the sixth, seventh and eighth got none.

## What this does not show

One play each, on virtual servers of one computer, while other work ran on it. A real server has many processors, so one less is a small part of them there. `docs/LIMITS.md` says what a person can do in both cases.
