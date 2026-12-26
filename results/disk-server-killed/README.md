# The disk server is killed or loses its link, and its machine must not notice

26 December 2026, the Linux on a Windows PC (WSL 2, Linux 6.18.58, Intel i7-9700K), a debug build of commit ef8252f34, whose storage server is that of de53afe1b. For 25 minutes three copies of the first test and one of the second ran side by side, each with its own seeds.

| Test | Runs | Requests | Kills | What else happened | Runs in which a machine could notice |
|---|---|---|---|---|---|
| Kills and broken links, `runs.txt` | 14,500 | 1,740,000 | 43,519 | 56,421 links broken while the server went on | 0 |
| Kills and stops of one ring, `ring-stopped.txt` | 6,000 | 720,000 | 18,055 | 21,141 rings stopped alone | 0 |

The two result files have a line for each 500 runs. `controls.txt` has the runs with a planted fault.

## What one run is

The test plays a machine with one to four rings, and has up to 32 requests open at once. They are writes, reads, discards and flushes on few sectors, so that most of them overlap. The storage server's code runs in a process of its own, and the test speaks to it over the link as the monitor does. Memory, the table of open requests and the disk are files, so they outlive the process.

The process is killed one to five times: between the two halves of a write, after a write and before its answer, after an answer and before the table knows of it, or at a random moment. 19,494 of the kills came while a request that the last kill had left open was still not answered. The rings come back in a random order, with random waits between them.

Between the kills up to eight links break at a random moment. The process goes on, gets a new link and the same table. 24,678 links broke before a ring with open requests was back. In 40,274 cases requests waited for others. The server drops those unanswered, and the next session takes them again.

In the second test the link stays, and one ring is stopped instead. What this ring still has is then answered before the stop is. In 3,120 stops that sent requests on before those of a ring that was not back yet.

In the end every request has to be answered once, without an error, and none may be marked as open. Every read, and the disk, is held against this:

1. A comes before B if A's answer was in the used ring before B was handed over.
2. For each sector there is one order of all its requests that keeps to line 1.
3. In it a read gives the bytes of the last write or discard before it, and the disk has the last of all.
4. The bytes of a sector are of one write: never a part of one and a part of another.
5. All sectors of one read are as they could be at one moment between its handing over and its answer.

So of two writes that were open at once either may be the last. A write that was handed over after the other one's answer has to be.

## A part of a sector

In two thirds of the runs of the first test a kill may leave a part of a sector on the test's disk. A real disk does not do that. The test does it because a request that comes too early then sees it.

The second test does without. A ring that is stopped early may send a read on while a write of another ring is still open. Either order is allowed for these two, but on such a disk the read finds the part of a sector that the kill left. In a first try of 2,500 runs, 59 of the 1,670 with such a disk ended that way, and none of the 830 with whole sectors (`half-sectors.txt`).

The storage server's own disk is a log. `a_write_that_a_kill_cuts_anywhere_in_the_log_is_there_whole_or_not_at_all` in `virtax/worker/storage/tests/engine/kept.rs` cuts a write in that log in 42 ways, for example in its head, in the checksum and at the borders of its sectors, and opens the disk again. The write was there whole or not at all. With the checksum not looked at (`no-checksum.patch`) that test fails.

## Do the tests see a fault?

Each of these patches puts one fault into the storage server. Both tests ran 200 times with each, with the same seeds. The numbers are the runs that found it:

| Patch | The fault | Broken links | One ring stopped |
|---|---|---|---|
| `dropped-answered.patch` | A request that is dropped with its link counts as answered. | 32 | 0 |
| `link-forces.patch` | A link that ends sends on what waited, in place of dropping it. | 0 | 0 |
| `stop-forgets.patch` | After the stop of one ring the others no longer know that they are behind. | 0 | 1 |
| `not-landed.patch` | A new session does not wait for the writes of the one before. | 0 | 0 |
| `new-first.patch` | New requests do not wait for those that were left open. | 16 | 5 |
| `rings-apart.patch` | Writes of two rings to one place do not wait for each other. | 126 | 0 |
| `cut-again.patch` | An answer that the table does not know of yet is not looked for after a kill. | 81 | 85 |
| `heads.patch` | What was left open is done again in the order of its place in the ring, not of its first turn. | 21 | 0 |
| `mark-first.patch` | The table says "answered" before the answer is in the used ring. | 69 | 71 |

Seven of the nine faults made runs fail, `stop-forgets` only one of 200, so the 100 runs without the variable can miss it. With two of them no run failed:

- `not-landed`: the test's disk is never slow enough for a late write of the former session to do harm. A neighbour finds this fault: `a_new_session_starts_only_once_the_writes_of_the_one_before_have_landed`.
- `link-forces`: the memory is gone by then, so what is sent on writes nothing, and a machine sees nothing wrong. The first test still fails with this fault, because it wants to see requests that are dropped, and there were none. `a_disk_whose_vmm_is_gone_with_writes_waiting_ends_without_touching_the_machine_s_memory` fails too.

Both neighbours are in `virtax/worker/storage/src/vhost/tests.rs`.

## A long run before this one that does not count

The first long run, with commit 6cb9e5874, was not clean. The reasons that we found lay in the test:

- 10,500 runs with broken links came to their end, and one of them failed. Five more parts of 500 runs had no end within 15 minutes. We looked into a sixth part while it hung. When a link ends, the memory can go between two steps of the server. It then takes the header of a flush for a read of no bytes. The storage server's own disk allows that, and the answer is not sent. The test's disk panicked.
- Of 9,000 runs with stopped rings one failed. In this run and in the failed one with broken links the server did nothing for 10 seconds, with a flush open. The test's disk did a real sync, and at that minute a build on the same PC wrote large files. Each of the two seeds passed when it was repeated 160 times. With a sync that sometimes takes 12 seconds the old test fails in the same way. So this is the likely reason, not a proven one.

The test's disk now takes a read of no bytes, and its flush waits a random time instead of a sync. None of these runs showed bytes that a machine may not see.

## Again

In `virtax/`: `VIRTAX_TEST_KILLED=1000,200 cargo test -p virtax-storage --lib vhost::tests::killed -- --nocapture`. The first number is the first seed, the second is how many. Without the variable each test does 100 runs, in less than a minute. A seed gives the requests, the waits and the ends, but not which thread goes first.

## What this does not show

- The disk is a plain file, not the log that a real disk of the storage server is.
- A process is killed, not Linux. No power is lost.
- Three places are cut exactly. Between two other steps that follow each other within nanoseconds a kill at a random moment hardly ever falls.
- The test plays the monitor. The monitor's own code does not run here.
- No machine resets its disk.
- The test looks into the rings by itself. Whether the server calls the machine is not looked at.
