# Another Linux under a running machine: what is fixed before the rounds that count

Written on 27 December 2026, after practice rounds with the same script on a small server, and before the first round that counts. Its SHA-256 stands on the page of the results.

`raise patch --kernel <version>` has a server go over to another Linux on purpose while its machines run on. How it does that says [DESIGN.md](../../docs/DESIGN.md#another-linux-on-purpose).

## Which build

A release made by `tests/qemu/release.sh` and installed by its own installer. Its commit, the commit of the tests and the sums of its archives stand in `begun.txt` of each part, which is written before the server starts. No file of it is changed, but for virtax's module where a round says so.

## What is played

On virtual servers with four processors and QEMU 8.2.2, on which Ubuntu's `7.0.0-56-generic` and `7.0.0-44-generic` are both installed and virtax's module is built for both. One script plays all of it in this order and stops at the first round that is not as this table says. The seed of each round is drawn by the test.

| Part | Rounds | What | It has to be |
|---|---|---|---|
| one, kept region of 2 GiB | `change-1` to `change-10` | the server goes from 56 to 44 and back, five times, with no restart in between | PASS `change_survived` |
| | `fresh-1` | from 56 to a fresh start of 56 | PASS `change_survived` |
| | `odd-1` | to 44, under a machine that holds an odd value in 80 registers (`tests/rounds/cpu/installed.sh`) | RIGHT |
| | `odd-2` | to 56, with that machine beside the usual one | PASS `change_survived` |
| | `refused-1` | a module that reads kept memory of format 5 is there for 44, and the server is told to go to 44 | it says no and names the format, and nothing changes: PASS `no_crash_continuous` |
| | `second-1` | a module made from another source is there for 44 | PASS `change_survived` |
| | `after-1` | one crash, one round without and one with a restart of the machine, on the server that went over fourteen times by then | PASS `crash_survived`, PASS `no_crash_continuous`, FAIL `guest_restarted` |
| | `lying-1` | the module for 56 reads format 5 and says 4 in its file, so the check before cannot see it | FAIL `guest_restarted`: the machine is lost |
| eight, kept region of 8 GiB | `eight-1`, `eight-2` | from 56 to 44 and back | PASS `change_survived` |

`refused-1` and `lying-1` are the controls. The first shows that a "no" changes nothing. The second shows that the judges see it when a machine does not go on.

PASS means that both judges say so, with the machine's memory, its two open connections and its disk ([what a round has to show](../../tests/rounds/README.md#when-a-crash-round-passes)).

## What has to be so besides

1. After each change `uname -r` names the Linux that was ordered. The judges ask that too.
2. After `second-1` the module that runs was made from another source than the one before it.
3. After each change `raise status` says that the server is protected again.
4. In the steps of each change none of the server's processors ran one of a machine when they stopped. After the crash of `after-1` the same line may have another number.

The silence that the caller hears is written down, and is no condition.

## What follows

- **All as planned:** the pages may say how often it was so, on virtual servers, between these two builds.
- **One is not as planned:** nothing more is played, its files stay and the page shows it. What was wrong is found before anything is played again, and all of it is then played anew under other names.
- **A round is INVALID or INCOMPLETE:** the page shows it with its reason, and the part is played anew from its beginning, once.
