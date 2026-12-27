# The answer to COMMIT crashes the server

A database says that a row is committed, and right after that the server's Linux crashes. Is the row still there for the caller who got the answer? And is it there when the server starts from its drive? [The plan](PLAN.md) says what is played, what counts and what we expected. It is commit c4c0724cf, and GitHub has its push at 06:10:07 UTC on 27 December 2026 (`gh api "repos/StephenSook/as-you-were/activity?ref=refs/heads/suite/commit-plan"`). The first round that counts began at 06:17:00 (`order.txt`). <!-- not a result: two times of that morning -->

| | The crash was ordered right after the answer | The same connection has its row | The transaction that was open during the crash could be committed | The row is there after a start from the drive alone |
| --- | ---: | ---: | ---: | ---: |
| Our release de53afe1b, 20 rounds | 20 of 20 | 20 of 20 | 20 of 20 | 20 of 20 <!-- fact: commit-ours-crash, commit-ours-connection, commit-ours-open-one, commit-ours-drive --> |
| virtax v0.1.19 alone, 5 rounds | 5 of 5 | 0 of 5 | 0 of 5 | 0 of 5 <!-- fact: commit-plain-crash, commit-plain-connection, commit-plain-open-one, commit-plain-drive --> |

All 25 rounds ended as the plan had said, and none broke off. While they ran nothing was built on that computer (`order.txt`). <!-- not a result: the two numbers of rounds in the plan, tests/rounds/test_commit_sum.py -->

**What our release does.** A second Linux waits in the server's memory. When the first one panics, the second one takes over, and the machines run on with what they had in memory. And when a machine flushes its disk, our release [waits for the server's own drive](../../virtax/worker/storage/src/engine/store.rs).

**What a round is.** One virtual server has one virtax machine with the official image of Postgres. A psql outside sends COMMIT. As soon as the answer has passed the caller's network card, QEMU sends the server an interrupt that no driver there knows, and its Linux panics. The server's drive is a file. It is put aside right after that order, before the next Linux begins. When the next Linux has begun, the same psql asks for its row, and a second psql commits the transaction that it had open during the crash. Whether this later COMMIT reached the drive was not asked: the drive had been put aside before it.

At the end of each round the server is ended with all its memory. Then it starts from the drive that was put aside, and Postgres recovers there. So nothing that was only in memory can answer the last question. The next round goes on from there, so each round is the first crash of a server that has just started. Many crashes in a row were not played here. <!-- not a result: how a round is made -->

Before the first round of a series the machine and the server write out once what they have in memory (`sync`). That is over before the first row is written, and no round has one. The plan says why. <!-- not a result: how a series begins -->

**When the crash came.** The order to crash came at most 0.7 ms after the answer was seen on the wire. The connection had its row again 2.02 s after the order at the longest. <!-- fact: commit-ours-order-ms, commit-ours-back-s --> The drive was put aside 2.4 to 5.6 ms after the answer. The panic stood on the server's console 5.1 to 14.6 ms after the answer, and the test looks there every 10 ms. So the first Linux ran on for some milliseconds, and what it wrote before the drive was put aside is on that drive. In the control `early` (below) this time was 2.7 to 6.0 ms, and it brought no row onto the drive. <!-- not a result: from times.json of the 25 counted rounds, tests/rounds/test_commit_sum.py -->

**Why the row is gone with virtax alone.** Not only the row was gone. The whole table was: in each of the 5 rounds Postgres says `relation "confirmed" does not exist`. The test makes a missing table anew when a round begins, so the table and the row were less than 4 s old at the crash. An older row can be on the drive, because Linux writes out by itself what it has in memory. virtax's page on [writes and flushes](https://docs.virtax.dev/internals/storage#writes-and-flushes) says of a flush: "It waits neither for the worker's own disk nor for the pool." We read that as the way virtax is meant to work, and not as a defect. <!-- not a result: from the log of Postgres and the times of each round, tests/rounds/test_commit_sum.py -->

**What was played before and does not count.** Nine series were played before, and `summary.txt` has them all. `commit_judge.py` is our program that reads the files of a round and answers yes or no to each question. The last column is what it says today. <!-- not a result: how many folders lie in before/ -->

| Series | What it was | What `commit_judge.py` says of it today |
| --- | --- | --- |
| `try-ours` | The first trial. After the start from the drive Postgres refused every question, for want of a line in a file that its image does not wait for. The program also says no to the crash, because there was no `sync` before the row, and to the connection, because the question was sent before the next Linux had begun | not as expected: faults of the test |
| `try-ours-2`, `early`, `try-plain` | The second trial. The test asked at once, and the Linux that was about to end still answered. So no answer over a connection counts. What the drive had was as expected | `try-ours-2` and `early` not as expected: a fault of the test. `try-plain` as expected, for there the connection had to be gone |
| `try-ours-3`, `early-2`, `try-plain-2` | The third trial, with the repaired test | as expected, 7 of 7 rounds |
| `uncounted-ours`, `uncounted-plain` | One round of each kind with the public programs, right before the counted ones | as expected, 2 of 2 rounds |

`order.txt` has the code with which the program of that day ended: 0 is as expected, and 1 is not. For `try-ours-2`, `early` and `try-plain` that code says the opposite of the table. The program of that day still counted answers that had come too early. It was corrected after that trial. <!-- not a result: what the end codes are, tests/rounds/test_commit_sum.py -->

`early` is our build with a Postgres that answers COMMIT before it has written the row (`synchronous_commit = off`). There the row was not on the drive in any of the ten rounds, so the last question can be answered with no. <!-- not a result: uncounted rounds, summary.txt has each -->

**What this does not show.** [The plan](PLAN.md#what-this-cannot-say) says it: no loss of power, no real server, one machine and one database, and twenty rounds say little about a fault that comes seldom. All 25 crashes are of one kind: an interrupt from QEMU, after which the console says `Kernel panic - not syncing: NMI: Not continuing`. The drive is a virtual one. <!-- not a result: the length of the series and how each crash was made -->

**Keys of the servers.** All these rounds were played before the loop searched each round for the keys of its server. Their files were searched afterwards, on 27 December 2026. None of 30 private keys of our test servers is in them, each one a key that `ssh-keygen` can read, and none of the 4 API keys of virtax on the 4 servers that played these series, which were read from the servers' drives. Each search had to find a line first that it had planted itself. Since then `commit_loop.py` searches the files of every round, and `commit_judge.py` refuses a new round without that. So [`tests/commit`](../../tests/commit/README.md) has changed after these rounds. The plan's tree id stands for them: commit c4c0724cf has that tree, and `order.txt` names it for both counted series. What `commit_judge.py` says of these rounds did not change. <!-- not a result: searches by hand over the files of this folder. The rest is asked in tests/rounds/test_commit_sum.py -->

| File | What it is |
| --- | --- |
| `PLAN.md` | What was fixed before the first round that counts |
| `order.txt` | When each series began and ended, with which tests, and how many builds ran beside it |
| `ours`, `plain` | The two counted series, one folder for each round: every question with its answer and its times (`clients.jsonl`), the times of the crash (`times.json`), the server's console and the log of Postgres |
| `before` | The trials, the control `early` and the two rounds right before the counted ones, in the same form |
| `summary.txt` | What `python3 tests/rounds/commit_sum.py results/commit` counts from these files |

`python3 tests/commit/commit_judge.py results/commit/ours` asks that program again about a series.
