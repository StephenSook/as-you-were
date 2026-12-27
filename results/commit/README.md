# The answer to COMMIT crashes the server

A database says that a row is committed, and in that moment the server's Linux crashes. Is the row still there for the caller who got the answer, and is it on the drive? [The plan](PLAN.md) was public before the first round that counts. It says what is played, what counts and what we expected.

| | The crash came right after the answer | The same connection has its row | The transaction that was open is committed | The row is on the drive alone |
| --- | ---: | ---: | ---: | ---: |
| Our release de53afe1b, 20 rounds | 20 of 20 | 20 of 20 | 20 of 20 | 20 of 20 <!-- fact: commit-ours-crash, commit-ours-connection, commit-ours-open-one, commit-ours-drive --> |
| virtax v0.1.19 alone, 5 rounds | 5 of 5 | 0 of 5 | 0 of 5 | 0 of 5 <!-- fact: commit-plain-crash, commit-plain-connection, commit-plain-open-one, commit-plain-drive --> |

All 25 rounds ended as the plan had said, and none broke off. While they ran nothing was built on that computer, and no other test server crashed. <!-- not a result: the two numbers of rounds in the plan, tests/rounds/test_commit_sum.py -->

**What a round is.** One virtual server has one virtax machine with the official image of Postgres. A psql outside sends COMMIT, and the server's Linux panics right after the answer has passed the caller's network card. The drive is put aside in that moment, before the next Linux begins. Then the same psql asks for its row, and a second psql commits the transaction that it had open during the crash. At the end the server starts from the drive that was put aside, and Postgres recovers there. So nothing that was only in memory can answer the last question. <!-- not a result: how a round is made -->

**When the crash came.** The order to crash came at most 0.7 ms after the answer was seen on the wire. The connection had its row again 2.02 s after the order at the longest. <!-- fact: commit-ours-order-ms, commit-ours-back-s -->

**Why the row is gone with virtax alone.** Its page on [writes and flushes](https://docs.virtax.dev/internals/storage#writes-and-flushes) says of a flush: "It waits neither for the worker's own disk nor for the pool." This is how virtax is meant to work, not a defect.

**What was played before and does not count.** Nine series were played before, and `summary.txt` has them all. <!-- not a result: how many folders lie in before/ -->

| Series | What it was | What the judge says of it today |
| --- | --- | --- |
| `try-ours` | The first trial. Postgres refused every question on the drive alone, by a file that its image does not wait for | not as expected: a fault of the test |
| `try-ours-2`, `early`, `try-plain` | The second trial. The test asked at once, and the Linux that was about to end still answered | the drive as expected, and no answer over a connection counts: a fault of the test |
| `try-ours-3`, `early-2`, `try-plain-2` | The third trial, with the repaired test | as expected, 7 of 7 rounds |
| `uncounted-ours`, `uncounted-plain` | One round of each kind with the public programs, right before the counted ones | as expected, 2 of 2 rounds |

`early` is our build with a Postgres that answers COMMIT before it has written the row (`synchronous_commit = off`). There the row was not on the drive in any of the ten rounds, so the last question can be answered with no. <!-- not a result: uncounted rounds, summary.txt has each -->

**What this does not show.** [The plan](PLAN.md#what-this-cannot-say) says it: no loss of power, no real server, one machine and one database, and twenty rounds say little about a fault that comes seldom. <!-- not a result: the length of the series -->

| File | What it is |
| --- | --- |
| `PLAN.md` | What was fixed before the first round that counts |
| `order.txt` | When each series began and ended, with which tests, and how many builds ran beside it |
| `ours`, `plain` | The two counted series, one folder for each round: every question with its answer and its times (`clients.jsonl`), the times of the crash (`times.json`), the server's console and the log of Postgres |
| `before` | The trials, the control `early` and the two rounds right before the counted ones, in the same form |
| `summary.txt` | What `python3 tests/rounds/commit_sum.py results/commit` counts from these files |

`python3 tests/commit/commit_judge.py results/commit/ours` asks the judge again about a series.
