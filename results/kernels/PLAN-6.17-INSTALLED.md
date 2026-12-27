# 6.17.0-42-generic with everything installed, and the repaired reader in every program that has one: what is fixed before it is played

Written on 27 December 2026 at 07:45 UTC, after all rounds of [the plan](PLAN-6.17.md) and of [its rest](PLAN-6.17-REST.md), and before any of these. Its SHA-256 stands on the page of the results.

## Why there are more

The reader is a library of ours. It is compiled into three programs: `raise-state`, which tells virtax's module where everything is, `raise`, and `raise-next`, which brings the machines back in the second Linux. In the trial `installed-617-trial` and in the three crashes `installed-617-1` to `-3` only `raise-state` was the repaired one. `raise-next` was the one of the build `6db2bdf1b09a`, without the three repairs. So there each machine got its rights of protection keys (PKRU) from the wrong place. It could not be seen: the machine of those crashes is a usual Linux, and it most likely had the same value as the server's programs. The rounds with the second program are not touched by this. The program that brings the machine back there was built with the repaired reader, and in the control with the other one.

Those crashes passed as the plan wanted, and they stay on the page as what they are. What they do not show is played here.

## Which programs

The build `6db2bdf1b09a`, with `raise/install` and `raise/image` of the commit `5bbd5e8cdafc`, twice:

- **the old reader brings back**: `raise-state` from `5bbd5e8cdafc` (SHA-256 `fe435d66bcddd34858f2acd7825d29c486dad0577eddf8feab8b2b33ae48f850`), and `raise-next` (`2effa47e10679eea5b606e9a298578329343c2e435dbd8c2436b5e66928e7969`) and `raise` of `6db2bdf1b09a`: what the first three crashes had;
- **the repaired reader brings back**: `raise-state`, `raise-next` and `raise` from `5bbd5e8cdafc`. The code of `raise-next` there is that of `6db2bdf1b09a` but for the reader and one test. Their sums stand in the list of the release, which each round keeps.

All other programs, virtax's among them, are those of `6db2bdf1b09a`. The kernel, the server and QEMU are those of the plan.

## What is played, in this order

| Series | What | It has to be |
|---|---|---|
| `installed-odd-617-control` | `tests/rounds/cpu/installed.sh`: the machine that holds an odd value in 75 registers, made with `vx`, on a server with the release in which **the old reader** brings back | WRONG, and PKRU the only register that it names |
| `installed-odd-617` | the same, with the release in which **the repaired reader** brings back | RIGHT |
| `repaired-617-1` to `-3` | `tests/rounds/run.py --suite A --takeover` with the second release, one new start of the server for each | PASS from both judges, with its two controls as in the plan |

The machine of the first two leaves the five registers alone that this KVM does not list. It has the seed 0, as every machine under an installed release.

One of the first two that is INCOMPLETE or INVALID is played once more at once, as `...-again`. When the control does not name PKRU, or names another register too, nothing more is played: then this way of looking cannot show the repair. When `installed-odd-617` is WRONG, or one of the three does not pass, nothing more is played, and the build leaves the table until it is known why.

## What follows

- **All of it is so:** the page says of these three that the repaired reader brought the machine back, names each program by its commit and its sum, and says of the first three that the old one did.
- **Otherwise** the page says what came out, and 6.17.0-42 is refused again.

A test holds the page: it may say of a crash on 6.17 that the repaired reader brought the machine back only when the files of that crash name another `raise-next` than that of `6db2bdf1b09a`.
