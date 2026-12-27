# The rest of the crashes on Ubuntu's 6.17.0-42-generic: what is fixed before they are played

Written on 27 December 2026 at 07:07 UTC, after five judged crashes on this kernel and one that was broken off, and before any other. [The plan](PLAN-6.17.md) stays as it is, with the SHA-256 `d978f72646734ceb6c29f4fbcb22b13c83266595c8cf9089b16c7f323f2fae50`. This says only how it goes on. Its own SHA-256 stands on the page of the results.

## What was played, and how each ended

| Series | Seed | Round | How it ended |
|---|---:|---|---|
| `trial-617` | 600 | `1-odd` | RIGHT |
| `control-617` | 640 | `1-odd-at-entry`, with the reader that lacks the repair for PKRU | WRONG, PKRU and no other register, as it had to be |
| `refused-617` | 641 | `1-odd-unlisted` | RIGHT: it stayed away, with the reason that was wanted |
| `places-617` | 601 | `CONTROL-odd` | WRONG, all 75 registers named, as it had to be |
| `places-617` | 602 | `1-odd` | RIGHT |
| `places-617` | 603 | `1-odd-nmi` | broken off by the test |

It was interrupted twice, and not once by a wrong round. After `control-617` the script that plays the series counted one verdict twice. In the round with the seed 603 the server crashed by an interrupt from outside, the second Linux came and the machine went on, and the test did not see the crash: it waits for the words "Kernel panic" on the server's console. Linux 7.0 can write there from inside such an interrupt. Linux 6.17 cannot, it keeps the words for later, and the second Linux begins before that. So this round has no verdict, and it is no success.

## What is changed

One thing, in `tests/qemu/server.sh` and `tests/qemu/common.sh`: after a crash by an interrupt from outside, the test also takes the line on the server's console in which the second Linux says that the first one ended for an NMI. The programs, the module, our reader, the judges and the rounds are the same. On the recorded console of the round with the seed 603 the old script finds no crash and the new one finds it. On the recorded consoles of 11 such crashes on Linux 7.0, 9 on 7.0.0-56 and 2 on 7.0.0-44, both find the same line.

## What is played, in this order

| Series | Seeds | What | Rounds |
|---|---|---|---:|
| `places-617-rest` | 604 to 611 | `1-odd-at-entry`, `1-odd-at-left`, `1-odd-at-told`, `1-odd-at-back`, `1-odd-at-interrupt`, `1-odd-calls`, `1-busy-nmi`, `2-busy`: the kinds that are left, with the seeds that they had | 8 |
| `replays-617` | from 612 on | `1-odd-nmi`, which was broken off, and then each round of `places-617-rest` that is INCOMPLETE or INVALID, once | 1 or more |
| `installed-617-trial` | drawn by the test | as in the plan | 1 |
| `installed-617-1` to `-3` | drawn by the test | as in the plan | 3 |

What counts as right, what a wrong round means and what follows is as the plan has it. No round that has a verdict is played again. When a series does not come to its end, nothing of the next one is played.
