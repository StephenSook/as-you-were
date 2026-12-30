# The joined release on 6.17.0-42-generic: what is fixed before its crashes

Written on 27 December 2026 at 08:46 UTC, before that release was built. Its SHA-256 stands on the page of the results.

[The plan for 7.0.0-44](PLAN-JOINED.md) says which build is meant, how it is installed and what has to come out, in five points. [The plan for 6.17](PLAN-6.17.md) orders one crash of the same kind on this kernel, by the same five points, as `joined-617-1`. That stays. Point 1 names three builds then, and not two.

One round is added. In three crashes on this kernel the program that brings the machines back had our old reader. It took one register from the wrong place, and the machine of `run.py` did not show it ([the page](README.md)). So a crash of that kind does not show by itself that the reader inside a release is the repaired one.

| Series | What | It has to be |
|---|---|---|
| `joined-617-1` | `tests/rounds/run.py --suite A --takeover`, one run | as the five points say |
| `installed-odd-617-joined` | `tests/rounds/cpu/installed.sh`: the machine that holds an odd value in 75 registers, on a server of its own with the joined release installed as it is handed out | RIGHT |

Both servers have a kept region of 2 GiB for machines. The second round is INCOMPLETE or INVALID: it is played once more at once, as `installed-odd-617-joined-again`. It is WRONG, or one of the five points is not so: nothing more is played, and the joined release is not called protected on this kernel. The control of this way of looking is `installed-odd-617-control`, which was WRONG and named PKRU alone.

Both as they have to be: the pages may say that this release protects machines on this build of the kernel, and beside it that it was one crash with a usual Linux and one with odd registers.
