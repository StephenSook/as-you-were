# The answer to COMMIT crashes the server: what is fixed before the first round that counts

Written on 27 December 2026, before any round that counts. Only this plan is in the folder so far. The list with the times (`order.txt`)
is written while the rounds are played, after this page and the programs that it names are in the repository.

## The question

A database says that a row is committed, and in that moment the server's Linux crashes.

1. Does the caller who got that answer still have its row, on the same connection? Can another caller commit the transaction that it
   had open during the crash?
2. Is the row on the server's drive, or was it only in memory?

[`tests/commit`](../../tests/commit) has the programs and says how each question is asked. One round is one crash and one start from
the drive alone.

## What is played

| series | rounds | seed | server |
|---|---:|---:|---|
| `ours` | 20 | 26 | our build de53afe1b208c09a2c00ff13f55d13dd59431939, from its release archive (`release.txt` with SHA-256 673a3d2ef063125aeae753ed8a5239d169278d4e594ed5a6e0704eaa5c2ae570) |
| `plain` | 5 | 26 | virtax v0.1.19 alone, as its makers publish it |

- Each series has a server, a virtax machine and a database of its own, and goes on from round to round with the rows that the drive
  has. The server has the crash and the start from the drive of all rounds behind it.
- The seed gives how long the transaction is open before each COMMIT, from 0.2 to 5 s. For the 20 rounds that is 3.8, 1.2, 1.2, 3.1, 0.5,
  3.9, 3.9, 0.4, 3.5, 2.6, 3.3, 4.8, 4.9, 2.2, 4.3, 4.0, 4.9, 0.3, 4.7 and 1.3 s. `plain` has the first five of them. The moment of the
  crash itself is not drawn: it is the answer to COMMIT on the wire.
- The order is `ours`, then `plain`. Both run on virtual servers on one computer, on the same drive. While they run nothing is built
  there and no other test server crashes.
- If the 20 rounds should not fit into one hour all the same, `ours` is played in two parts, `ours-1` and `ours-2`, each with a database of
  its own. The second part has the times that the first one left (`--skip`).
- The programs are those of `tests/commit` whose tree in Git has the id `ef2791fda26e649016b277ce981efaef5fc253b2`
  (`git rev-parse <commit>:tests/commit`). In it `commit_judge.py` has the SHA-256
  `9a1120f63c1e6fde0a0794847123335be1d8bd54e0c5dd6429cc6061c5c8aea3`. `order.txt` names the commit whose tests were played, and that
  commit has to have this tree.

## What the trials showed, and what they did not

Three trials were played on 26 and 27 December. None is counted. Each of the first two found a fault of the test, and it was repaired before
the next one. In the third nothing had to be repaired.

**The first, one round of `ours`, 26 December.** It ended with 1.

- It showed: the same connection had its row after the crash, and the transaction that was open during the crash was committed. Both
  answers came 3 s after the crash.
- It did **not** show that the row was on the drive alone. The server started from the drive, and Postgres recovered there. But it refused
  every question. The file that says who may log in (`pg_hba.conf`) had lost the line that the image writes at its first start. As we read
  its script, the image does not wait until that line is on its disk.
- The judge also called the crash itself wrong. It waited for a line that a quiet Linux does not write.

Since then the machine and the server write out once what they have in memory (`sync`), before the first round of a series. That is there for
the image's own line alone. It is over before the first row is written, and no round has one. `times.json` of each round has the time of that
sync and the time at which the row was sent, and the judge calls the crash wrong when the sync was not first. So the sync cannot be what kept
a row.

**The second, one round of `ours`, five of `early` and one of virtax alone, 27 December.**

- It showed: with `ours` the drive alone had the confirmed row and not the open one. With `early`, where Postgres answers before it writes, the
  drive had no confirmed row in 5 of 5 rounds. With virtax alone the drive did not have it either. So that question can be answered with no.
- It did **not** show that the connections went on. The control with virtax alone said that they had, and that cannot be. After the order
  to crash the first Linux still answers for some milliseconds, and the test had asked in that time: all those answers came within 23 ms.

Since then the test asks only after the next Linux has begun, and the judge takes no answer to an earlier question.

**The third, the same seven rounds with the repaired test, 27 December at 05:25 UTC.** All seven ended as expected.

| | crash as ordered | same connection | open transaction | drive alone |
|---|---|---|---|---|
| `ours`, 1 round | yes | yes | yes | yes |
| `early`, 5 rounds | yes, 5 times | yes, 5 times | yes, 5 times | no, 5 times |
| virtax alone, 1 round | yes | no | no | no |

The order to crash came 0.5 to 0.6 ms after the answer was seen on the wire, and the drive was put aside 2 to 5 ms after the order. The next
Linux began after 0.5 to 1.1 s with our build and after 11 s with virtax alone, and the questions were asked after that. From the first
question of a round to its last answer it took 23 s in the round of `ours`, 19 to 23 s in the five of `early` and 34 s in the round of virtax
alone. The starts of the servers come on top of that. So 20 rounds of `ours` and 5 of `plain` fit into one hour.

## What counts

`commit_judge.py` decides it from the raw files alone. A round has four answers: the crash came as ordered, the same connection has
its row, the open transaction could be committed, and the drive alone has each confirmed row and no other.

- **A round of `ours` holds** when all four are yes. The number that is told is how many of the 20 held.
- **A series of `ours` ends at the first round that does not hold.** Then the number is told as it is, with the rounds that were not
  played, and the fault is looked for. It does not matter whether the fault is ours, virtax's or the test's.
- **A round breaks off** when something fails before the crash is ordered, or when the drive could not be kept. It says nothing. It is
  shown with its reason, and the rest is played as a part of its own with the times that are left. That is done twice at most.
- All rounds are shown with their raw files. The programs are not changed between the first round and the last.
- Practice rounds and the control `early` were played before and are not counted. One more round of each kind is played with the public
  programs right before the counted ones, on the servers of the trials, and is not counted either. If it is not as expected, nothing is
  counted until that is understood. The page of the results shows all of these too.

## What we expect

1. `ours`: 20 of 20 with four times yes.
2. `plain`: the crash comes as ordered, and the other three answers are no, five times. The machine starts again from its disk. The newest
   confirmed row is gone. virtax's page on [writes and flushes](https://docs.virtax.dev/internals/storage#writes-and-flushes) says of a
   flush: "It waits neither for the worker's own disk nor for the pool." This is how virtax is meant to work, not a defect.
   In a round in which Linux had written the row out by itself before the crash, the row is there, and we show that round so.

## What this cannot say

- It crashes Linux and does not cut the power. What the server had handed to its drive counts as written, also what the drive had not
  yet put away for good. [`disk-power`](../disk-power) is about that.
- The servers are virtual ones with one machine, one database and two callers.
- Between the answer and the panic lies the time that this computer needs to see the packet and to give the order. `times.json` has it
  for each round.
- Twenty rounds find a fault that comes often. They say little about one that comes seldom.
