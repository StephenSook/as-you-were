# The answer to COMMIT crashes the server

One virtual server and one virtax machine with the official image of Postgres. A psql outside writes a row and asks for COMMIT. The
server's Linux panics right after the answer has passed the caller's network card. Then two questions are asked.

**Does the caller see anything?** The same psql asks for its row over the same connection, and a second psql commits the
transaction that it had open during the crash.

Both ask only when the next Linux has begun. After the order to crash the first one still answers for some milliseconds, and such an
answer says nothing about a crash. In our trial with virtax alone it gave the row and committed the open transaction that way, 4 and
6 ms after the answer to COMMIT, and the round looked as if all had gone on. The judge takes no answer to an earlier question.
<!-- not a result: what a trial showed that is not counted -->

**Is the row on the drive?** Our second Linux has the memory of the machine, so the first question alone would also be answered well
by a row that was never written. Therefore the server's drive is put aside at the crash, before the next Linux begins. When the
first question is answered, QEMU is ended, and the server starts from that drive alone. Postgres starts anew there, finds that it
was not shut down and recovers. It has to have each row that was confirmed and no other. The next round goes on from there.

| File | What it is |
|---|---|
| `commit_loop.py` | plays the rounds, and stops at the first one that does not end as expected |
| `commit_judge.py` | says what came out of each round, from the files alone, at any time |
| `commit_keys.py` | refuses a round whose files were not searched for the keys of its server, or hold one |
| `test_commit.py` | both with a made-up server and planted faults |

    AYW_STATE=<folder> AYW_NET=<free number> tests/rounds/next.sh ready 1 <our release>
    AYW_STATE=<folder> AYW_NET=<same number> python3 tests/commit/commit_loop.py ours <new folder> --server 1 --rounds 100
    python3 tests/commit/commit_judge.py <that folder>

What each round is asked, and what was expected before the first one was played:

| | our build | our build, and Postgres answers COMMIT before it has written (`early`) | virtax alone (`plain`) |
|---|---|---|---|
| the crash came after the answer, and the drive was kept before the next Linux began | yes | yes | yes |
| the same connection has the row, from the same process of Postgres | yes | yes | no |
| the open transaction is still open, and can be committed | yes | yes | no |
| the drive alone has each confirmed row, and no other | yes | **no** | **no** |

`early` is there to show that the last question can be answered with no. If Postgres has written the row in the short time between
its answer and the crash all the same, the answer is yes, and that round says nothing.

With virtax alone Postgres waits for its disk as it should. But virtax confirms a write when the server has it in memory, and its
page on [writes and flushes](https://docs.virtax.dev/internals/storage#writes-and-flushes) says that. So a row of the last moment
before a crash is expected to be gone. That is how virtax is meant to work and no defect of it. A row that is some time older can be
there: Linux writes out by itself what it has in memory.

Before the first round the machine and the server write out once what they have in memory. The image writes who may log in at its
first start and does not wait for its disk. In our trial that line was gone after the crash, and Postgres refused every question.
That is no fault of a build: nothing had said that this line was written. The first row comes after that step, no round has one,
and the judge looks at both times. So it cannot be what kept a row.

**Is a key of the server in the files?** After each round, also one that breaks off, the loop searches all its files for the server's
private keys and for the API key of virtax there, also in what is compressed. The search is that of
[`tests/rounds/run.py`](../rounds/run.py): [`tests/ci/keys.sh`](../ci/keys.sh) first has to find a line that it planted itself. `key-scan.json` in the round has what came
out. The series ends at the first round that is not "checked", and the judge refuses it. The loop does this since 27 December 2026, after
the rounds of [`results/commit`](../../results/commit/README.md) were played. The judge takes those 11 series without it, by the SHA-256
of their times, and no others. What was searched there afterwards stands on their page. <!-- not a result: what the programs do, and how
many series lie there -->

**What this does not show.** The crash is one of Linux and no loss of power: what the server had handed to its drive counts as
written, also what the drive had not yet put away for good. [`results/disk-power`](../../results/disk-power) is about that. The
server is a virtual one with one machine, and the interrupt that crashes it comes from QEMU. Between the answer and the panic lies
the time that this computer needs to see the packet and to give the order. Each round has it in `times.json`.
