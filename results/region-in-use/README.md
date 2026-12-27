# What a protected worker tells virtax of its region, played on virtual servers

26 December 2026, AMD EPYC 4345P, QEMU 8.2.2, virtual servers with Linux 7.0.0-56-generic of Ubuntu 24.04, installed from the release archive of commit cacfb9306. That commit has the change of the worker that ends with f70d20c4f: the worker writes the memory in use of its region into the cluster's state itself, when the entry there is off by more than a sixty-fourth of the region (at most 1 GiB). One turn of four plays, one after the other. It counts for no number.

- `turn.txt` is what the programs said, as they said it.
- `expected.txt` is what we wrote down before the turn. A correction was added to it before the turn began, and the first text stayed.

## 1. virtax was there before our installation (there-before-1): as it has to be

A new virtual server with 6144 MiB and 4 processors got virtax as its makers publish it, then our build of virtax, then our installation with a region of 1 GiB. virtax counts that region as 976 MiB.

- A machine of 512 MiB started after 2 s, at the first try.
- One of 320 MiB started beside it. The first wrote 350 MiB, the second 180 MiB. Then 730 MiB of the region were in use and 245 MiB were left.
- A third one of 320 MiB got no place for 30 s: "no worker has room for the machine". It was turned away 9 times, each time rightly.
- The small one was stopped and removed. The region had 524 MiB left at once. The next one of 320 MiB started 18 s after its order began. In that time it was turned away 4 times although it would have fit. virtax still had 730 MiB in use, the number from before the removal. The worker asks the module every 5 s and tells virtax every 10 s, so what virtax goes by can be about 15 s old (`docs/LIMITS.md`). The tries were 4 s apart.

Why the machines write their memory first: virtax goes by the memory that is in use. A machine that has written little leaves so much of the region free that a new machine gets its place even with a number that is out of date. Only when the region is nearly full by what is in use does the place of a removed machine depend on the new number.

## 2. Two machines on a full region, with a crash (repair-crash-1): 2 checks wrong

`tests/qemu/short.sh <server> crash` on a region of 1 GiB.

- "it went on in a second Linux with both machines": ok. The region filled, a machine stood still, and it went on when the other was stopped, in the same start: ok.
- Wrong: "virtax promises the region once: wanted 1, got 1.0" and "and twice when that is written: wanted 2, got 2.0". The check compared the text of jq with 1 and 2, and jq 1.7 writes a number as virtax wrote it, so 1.0. The setting itself worked: with 2.0 both machines of 768 MiB got their place. dbd35a675 compares the number. The play with that change is a new round with its own name.

## 3. How many machines a region of 8 GiB takes (repair-room-1): room 3 of 3

`tests/qemu/room.sh` on a virtual server with 14336 MiB, a region of 8 GiB, which virtax counts as 8018 MiB.

- 15 machines of 512 MiB got a place without any setting, and the 16th got none.
- Each wrote its memory, each answered, and each went on over the crash.
- After the crash one more got no place. After the restart, with all machines gone, one did.
- virtax's number for the memory in use: in the rows taken after a pause it was off the region by 1 to 10 MiB. While machines were made 3 s apart, it was behind by up to 398 MiB, and it caught up about every 10 s.

## 4. The same as 2 without the crash (repair-short-1)

The same 2 checks wrong, for the same reason. Every other check ok.

## What this does not show

One turn, on virtual servers of one computer. That the worker proposes only once for one report was not looked at here: the test `virtax/worker/bin/src/real_region_tests.rs` counts that. A cluster with a worker of ours beside a plain one, and the installer, are in later turns.
