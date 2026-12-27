# Begun once more: what happened, and what is fixed before it goes on

Written on 26 December 2026 at 22:51 UTC, after the trial and one round, and before any other. Corrected at 23:45 UTC, still before any other round. Its SHA-256 stands on the page of the results. [The plan](PLAN.md) stays as it is.

## What happened

- The first set-up, at 22:20 UTC, stopped before its crash: the test had not brought a file to the server. Nothing was played.
- `trial`, seed 1, at 22:47 UTC: `1-odd` is RIGHT.
- `places` began with its first round, seed 101, the kind `CONTROL-odd`. In it the second Linux has to change one bit in every register that it has read, and the machine has to name all 80. It named 79. The one that it did not name is `MISC_ENABLE`. So the control was not as it has to be, and the run ended there, as the plan says.

## Why

The fault was in the test's control and not in the release. The control has a list of the registers that it changes (`tests/rounds/cpu/src/odd.rs`), and `MISC_ENABLE` was not in that list. So nothing had changed it, and the machine was right not to name it.

The trial without a crash did not show this. It changes each register alone from outside (`tests/rounds/cpu/odd/try.sh`), and the machine named 87 of 87 there. But `MISC_ENABLE` was not among the 87: KVM lets a machine write this register bit by bit only after its monitor has written it once. virtax's monitor does that, and the trial did not. It does so now (`ae8c32e9d`): 88 of 88 were named, each alone, and `MISC_ENABLE` is one of them.

The list has the register now (`c4fbc6947`), and a test holds the control's list against the machine's own, so that none can be left out again: it was seen red with the list as it was, and green now. This list is used in `CONTROL-odd` alone. Nothing else of the programs or of the judge was changed.

## What is played now

1. A new trial, `trial-2`, the kind `1-odd` with the seed 2, because the test's program was built anew. It is not counted.
2. `places` and `chance` from their beginning, with the kinds, the order, the numbers and the seeds of the plan: 101 to 118 and 201 to 206.
3. Then the trial and the one round of [the installed release](PLAN-INSTALLED.md), as fixed there.

The round that was played is kept, and shown on the page as `places-stopped`. All that counts as right, and what is done with a round that is wrong, incomplete or invalid, is what the plan says.
