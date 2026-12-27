# The release 0c6fcfa0f832 on 7.0.0-56-generic: what is fixed before its crashes there

Written on 27 December 2026 at 18:46 UTC, after the four rounds of this release on 7.0.0-44 and 6.17.0-42, and before its archive was installed and crashed on this kernel. Its SHA-256 stands on the page of the results.

The code of this commit, built anew, was crashed 12 times on 7.0.0-56 before the release was handed on. No machine of virtax was on that server, and what ran was not the archive that is handed out. So nothing says yet that this archive brings a machine back on the kernel on which nearly all our other crashes were.

[The plan for 7.0.0-44](PLAN-JOINED.md) goes for this kernel word for word, with its name in the place of the other one: the same archive, the same installer, the same tests, a virtual server with QEMU 8.2.2 and a kept region of 2 GiB, and the same six points.

| Series | What | It has to be |
|---|---|---|
| `joined-56-1` | `tests/rounds/run.py --suite A --takeover`, one run | as the points 1 to 5 say |
| `installed-odd-56-joined` | `tests/rounds/cpu/installed.sh`: the machine that holds an odd value in 80 registers | RIGHT |

One that is INCOMPLETE or INVALID is played once more at once. When one of them fails or is WRONG, nothing more is played, the page shows it, and the release is not handed out as one that protects machines on this kernel until it is known why.

Both as they have to be: the pages may say that this release, as it is handed out, was crashed on all three builds of the kernel in its table.
