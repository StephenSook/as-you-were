# A crash between the two halves of a step of the installer

On 27 December 2026 the whole of `tests/qemu/install.sh` ran twice, each time on a new virtual server of 8192 MiB. QEMU ran it on an AMD EPYC 4345P. Its part "a crash in the second after a step" writes what a crash leaves between the two halves of two steps of my installer. Then it calls the installer again, and the removal after that. <!-- not a result: what was played -->

## The two steps

- **The kernel's own answers to its errors.** The installer keeps a copy of the three settings with which the kernel answers its own errors (`kernel.panic_on_oops`, `kernel.hardlockup_panic` and `kernel.panic`), so that a removal can give them back. Before the repair `3584e3665`, a crash in the second after my own file of them was written left that copy empty. A further run took my file for proof that the copy was there.
- **The dump tool.** The installer switches a dump tool off with a link to `/dev/null`, and writes the name of the link down for the removal. Before the repair `606abaec9`, it made the link first and wrote its name down after that. A crash in between left the tool off, and nothing of mine named it.

The test writes both states: an empty copy, and a link whose name is not written down. <!-- not a result: what the test writes -->

## The two runs

All commits on this page are lab commits, not public under these ids ([their ids here](../../docs/COMMITS.md)). `7ebfe7feb` is in my private repository alone.

| Run | Installer and programs | Tests | Outcome | File |
|---|---|---|---|---|
| Before the repairs | the release of `8bb375e55` | `7ebfe7feb`: the same `raise/` and `virtax/` as `8bb375e55`, and the new part of the test | 354 ok, 5 failed | `red.txt` |
| With the repairs | the release of `7c24ff97f` | the same commit | 359 ok, 0 failed | `green.txt` |

<!-- not a result: the tests' own counts at the end of each file -->

## What the run before the repairs shows

Three of the five checks that failed are the new ones: "a further installation writes the copy again, from what it noted before it changed anything", "and names the dump tool again, which was on before us" and "and the kernel answers its own errors as before us, before the next start too". I had expected these three. <!-- not a result: from red.txt -->

The other two are older checks of the way back, and I had not expected them to fail:

- "settings, mounts, units and drivers are those from before": after the removal and a restart, `kdump-tools.service` was still masked by its link to `/dev/null`, and `panic_on_oops` was 0 where it had been 1.
- "the dump tool has its own second Linux again": it had none. <!-- not a result: from red.txt -->

Both come from the two states that the test wrote. So after a crash in that second, the old installer did real harm after its own removal. The server's own crash dumps stayed off, and until the next start the kernel kept my answers to its errors: `panic` was 10 and `hardlockup_panic` 1, where both had been 0. Nothing said so. <!-- not a result: from red.txt -->

## What the run with the repairs shows

All 359 checks passed, the three new ones among them. After the removal the dump tool was on again and had its own second Linux, and the kernel answered its own errors as before me. <!-- not a result: from green.txt -->

## What this does not show

- A real crash in that second. The test writes the state that such a crash leaves. It does not crash the server between the two halves.
- A real server. The drives, the cards and the firmware are QEMU's.
- Other steps of that kind. This page plays the two steps of the installer and no others.

## About the files

- `red.txt` and `green.txt` are as `tests/qemu/install.sh` wrote them. `runs.txt` has when each run began and ended, from the script that started both, without the address of the server.
- The numbers in the table are the test's own counts, at the end of each file. Whoever counts the lines that begin with `ok` finds more: the installer prints such lines too, and they stand between those of the test.
