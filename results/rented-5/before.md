# Plan of ten crashes of the same rented server with a newer build, written down before the first one

This page is a plan. It says nothing about how the rounds end. `order.txt` has all ten rounds with their seeds, loads and waits. `what.txt` names the build and the SHA-256 of its `release.txt`, the commit of the judges and the SHA-256 of the program of the loads. Both files and this page are committed before the first crash.

**What is asked.** The 100 crashes of `results/rented-4` were played with the build de53afe1b. After them more work was joined, and this is the build that came out of it. Does it do the same on the same real server? It gets ten rounds of its own. No number of the two builds is put together.

**What is played.** Everything is as `results/rented-4/before.md` says it, and these parts of that page hold here word by word: "What is played", "The loads", "The moment", "What has to be so before each order", "What can be lost without a fault of the server", "A round without a verdict" and "Between two rounds".

**Only the build is new.** The two judges, the caller, `deaf.py` and the scripts that play a round are taken from the commit de53afe1b, as for the 100 rounds, and not from the new build. They are the same files, byte for byte. So a difference in the outcome cannot come from another way of asking. The script that gives the orders is the one of the 100 rounds too. (`tests/hundred` is another test. It plays on virtual servers only.)

- The ten rounds: `idle` and `net` two times each, `disk` and `eight` three times each. The order was drawn, and so were the two waits of each round.
- In one round, which was drawn, one more machine is asked over one old connection until 600 seconds after the comeback.
- There is no practice before them. The scripts are those of the 100 rounds.

**What a round counts as.** It gets one of the four words of `results/rented-4/before.md`, by the same rule and the same program: whole; it went on, and a trap was missed; no verdict; not whole.

**When it ends.** After the tenth round, or at the first round that is not whole. That is stricter than for the 100: a missed trap ends it too, and so does a round without a verdict. Nothing more is ordered then. No round is made again and none is added. The rounds that were not played are named as not played. An order that was given counts as one of the ten, whatever came of it. The last order is given before 29 December 2026, 21:00 UTC, because the server is rented until a fixed hour.

**What ten rounds can show.** If all ten went on, the true share for crashes like these is at least 69.1%, with 95% confidence (Clopper-Pearson, two-sided). <!-- not a result: calculated from the number of rounds --> So ten rounds can find a fault that comes often. They cannot show that a rare one is not there. The result is told whatever it is, with every round.
