# What a protected worker tells virtax of its region, played on virtual servers

26 and 27 December 2026, AMD EPYC 4345P, QEMU 8.2.2, virtual servers with Linux 7.0.0-56-generic of Ubuntu 24.04, installed from the release archive of commit cacfb9306. The commits on this page are lab commits, not public under these ids ([their ids here](../../docs/COMMITS.md)). cacfb9306 has the change of the worker that ends with f70d20c4f: the worker writes the memory in use of its region into the cluster's state itself, when the entry there is off by more than a sixty-fourth of the region (at most 1 GiB). Four turns, one after the other: four plays, then a cluster with a plain server beside mine, then the installer, then the crash with two machines once more, as the first round of a later turn. It counts for no number.

- `turn.txt`, `mixed.txt` and `install-turn.txt` are what the programs of the first three turns said, as they said it. `mixed.jsonl` is what the second one wrote down, and `install.txt` is the whole output of the installer's test. `crash-2-turn.txt` is the log of the fourth turn up to the end of its first round, and `crash-2.txt` is what that round's test said.
- `expected.txt`, `expected-mixed.txt`, `expected-install.txt` and `expected-crash-2.txt` are what I wrote down before each turn or round. A correction was added to `expected.txt` before its turn began, and the first text stayed. That first text named the numbers of hand-in-3, a play of mine of 26 December on a virtual server of 14 GiB with the build of de53afe1b, which told virtax the whole memory of the server. Its files are not in this repository.

## 1. virtax was there before my installation (there-before-1): as it has to be

A new virtual server with 6144 MiB and 4 processors got virtax as its makers publish it, then my build of virtax, then my installation with a region of 1 GiB. virtax counts that region as 976 MiB.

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

`tests/qemu/room.sh` on a virtual server with 14336 MiB, a region of 8 GiB, which virtax counts as 8018 MiB. After this turn I took one step out of the script: it wrote an `overcommit` by the rule of an earlier build, which this one no longer needs. It ran only when two more machines would have fit, so it did not run here.

- 15 machines of 512 MiB got a place without any setting, and the 16th got none.
- Each wrote its memory, each answered, and each went on over the crash.
- After the crash one more got no place. After the restart, with all machines gone, one did.
- virtax's number for the memory in use: in the rows taken after a pause it was off the region by 1 to 10 MiB. While machines were made 3 s apart, it was behind by up to 398 MiB, and it caught up about every 10 s.

## 4. The same as 2 without the crash (repair-short-1)

The same 2 checks wrong, for the same reason. Every other check ok.

## 5. A plain server beside mine (repair-mixed-1): as it has to be

`tests/rounds/three.sh mixed` on three virtual servers with the sizes that three.sh gives them. Server 1 has the caller's way in, servers 2 and 3 have a worker each, and each of the three has a control node. Nothing crashes. In four states machines of 512 MiB were made, with no server named for them, until virtax had no room for one for a minute.

| State | worker-2 | worker-3 |
|---|---|---|
| ours: our build on all three servers | 5 | 5 |
| controls: the control nodes as virtax publishes them | 5 | 5 |
| plain: and server 3 as virtax publishes it, without a region | 5 | 32 |
| back: my control nodes again, server 3 still plain | 5 | 32 |

- Every machine answered, and `wrong` is empty in all four lines of `mixed.jsonl`. No control node said that it applies the cluster's changes with another build.
- A protected worker had a region of 3 GiB, which virtax counts as 2988 MiB, with `overcommit` 1.0. 5 machines of 512 MiB are 2560 MiB, and a sixth would be 3072.
- The plain worker had 8429.5 MiB, the memory of its server, with `overcommit` 2.0. 32 machines are 16384 MiB, and a 33rd would be 16896, more than twice 8429.5.
- Not shown here, although the expectation said it: that the control nodes as virtax publishes them write the number of memory in use that my worker sends.

## 6. The installer (repair-install-1): 2 checks wrong, in the test

`tests/qemu/install.sh` of cacfb9306 on a new virtual server with 8192 MiB and 4 processors. 353 checks were ok and 2 were wrong, in 22 minutes.

- Wrong: "what does not go away stays the reason, and so does what is missing" and "and after an hour once more": wanted 1 1 2, got 1 1 3. The test moves raise-first away, switches kernel.panic_on_oops off, and counts the lines NOT PROTECTED that raise-watch writes then. It wanted two: the setting, and that the second Linux' image cannot be made. Since e5907f5a8 raise names a program of mine that is gone from the drive as a reason of its own, so there are three. The fault is in the test and not in the build.
- dd7c0baa9 repairs the test: it wants the three lines by their words, and no number. That repair was not played in this turn.

## 7. The crash with two machines once more (repair-crash-2): as it has to be

`tests/qemu/short.sh <server> crash` as in 2, with the tests of dbd35a675, which compare the setting as a number, and the same release.

- 15 checks ok and none wrong: "short: all as it has to be".
- "virtax promises the region once" and "and twice when that is written" are ok now.
- Both machines went on in a second Linux, and the one that stood still went on when the other was stopped, in the same start.

## What this does not show

Four turns, on virtual servers of one computer. That the worker proposes only once for one report was not looked at here: the test `virtax/worker/bin/src/real_region_tests.rs` counts that.
