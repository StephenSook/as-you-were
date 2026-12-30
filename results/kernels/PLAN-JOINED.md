# The joined release on 7.0.0-44-generic: what is fixed before its crash

Written on 27 December 2026, 03:33 UTC, before that release was built. Its SHA-256 stands on the page of the results. One round was added at 08:53 UTC on the same day, also before that release was built: `installed-odd-44-joined`. The form before had the SHA-256 `a77755b2d373fa97b785b9687ea3892e1351bff22e83970b96f2d4620788940c`, and nothing was changed but this round, point 6 and what follows from it. The plan for 6.17.0-42 means the points 1 to 5.

`7.0.0-44-generic` was crashed with the build `6db2bdf1b09a` and two later files in it ([the page](README.md)). The next release is another build: the program that brings the machines back, the one that keeps the network, the first program of the second Linux and virtax's worker and monitor have all changed since. So until this round was played, our pages say with what that kernel was crashed, and do not say that the release protects machines on two kernels.

## Which build

The one that is built from the joined tree, as it is packed and handed out. No file of it is changed for this round. Its commit was not known when this was written. It goes into `joined.txt` beside this plan, with the time and with the sum of its list `raise/bin/release`, before the server of the round starts.

## What is played

- A virtual server, new for this, with Ubuntu's 7.0.0-44-generic from Ubuntu's own archive, on the QEMU 8.2.2 of the other rounds. `nousershstk` has to stand on its kernel line.
- The release is installed by its own installer, with the check before it. The server is started once more.
- **One** run of `tests/rounds/run.py --suite A --takeover`, named `joined-44-1`: a crash, a round without a crash, and one in which the machine is started again, in the order that its seed gives. The test draws the seed.
- **One** round of `tests/rounds/cpu/installed.sh` after it, named `installed-odd-44-joined`, on a server of its own with the same release and a kept region of 2 GiB: a machine that holds an odd value in every register that it may write, and names each one that comes back changed. A crash with `run.py` does not show by itself that the reader inside a release takes each register from the right place, because its machine is a usual Linux. On 6.17 we had such a case ([the page](README.md)).

Before that everything up to the first crash is played once on another server, without a crash. There is no trial with a crash: the first crash of this release on this kernel is the one that counts.

## What has to come out

1. The check before the installation says `ok    kernel        7.0.0-44-generic`, and names both builds.
2. After the start `raise status` says that the server is protected, on Linux 7.0.0-44-generic.
3. `meta.json` of each round names that kernel, the commit of `joined.txt`, and for each program the sum that the release's list has.
4. The crash: both judges say PASS, `crash_survived`.
5. Without a crash: PASS, `no_crash_continuous`. With the machine started again: FAIL, `guest_restarted`. This is the control, and with a PASS there the run says nothing.
6. The machine with the odd registers: RIGHT. When it is INCOMPLETE or INVALID, it is played once more at once, as `installed-odd-44-joined-again`.

The silence is written down and is no condition.

## What follows

- **All six are so:** the pages may say that this release protects machines on two builds of the kernel, and say beside it that it was one crash with a usual Linux there and one with odd registers.
- **FAIL or WRONG, or point 1, 2 or 3 is not so:** nothing more is played, the raw files stay, and the page shows the round. The release is then not called protected on `7.0.0-44-generic`. Whether the build leaves the table of the release is decided before it is handed out, and the page says how.
- **INVALID or INCOMPLETE:** the round is shown with its reason and played again once, as `joined-44-2`. If that one says nothing too, it stays "not shown".

One crash is no rate. It shows that the parts that changed work together on that kernel once.
