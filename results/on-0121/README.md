# Three crashes with our build on virtax v0.1.21

3 of 3 passed. <!-- fact: on-0121-went-on-qemu-036859a4-b7b2ed31 --> `orders.txt` says what a pass is and what counts, and was public before the first crash.

What we hand in is based on virtax v0.1.19. This branch has the same changes on v0.1.21, and these are its first counted crashes. They were played on 27 December 2026 with the build of commit 036859a4f.

| Round | judge.py | recheck.go | Confirmed numbers on the disk | Silence |
|---|---|---|---|---|
| `on-0121-1` | PASS | PASS | 245 of 245 | 2546 ms <!-- fact: on-0121-silence-on-0121-1 --> |
| `on-0121-2`, the worker started again before the crash | PASS | PASS | 225 of 225 | 1840 ms <!-- fact: on-0121-silence-on-0121-2 --> |
| `on-0121-3` | PASS | PASS | 117 of 117 | 1508 ms <!-- fact: on-0121-silence-on-0121-3 --> |

In each round the machine kept its memory and both open connections. Of the numbers on the disk, 115 were confirmed before the crash, in the three rounds together, and 115 of 115 were there after it. <!-- fact: on-0121-confirmed-before-on-disk-qemu-036859a4-b7b2ed31 --> The others were confirmed after it.

In the second round the new worker had found the machine 726 ms before the order to crash. <!-- not a result: worker_restarted_ms in on-0121-2/judged/rounds.jsonl -->

**What else each round has.** A case in which nothing happens: both judges said PASS each time. And a case in which virtax restarts the machine in good order: both said FAIL each time, as they must, since the machine is another start then. The search for keys of the server in the files says "checked" for all nine cases.

**What it does not show.** One virtual server with four processors, one small machine on it, and a panic that was ordered. Three crashes are no rate. The real server, the cluster and the power cuts were not played with this build, and there is no round of virtax v0.1.21 alone here to compare with. Other builds of ours ran on the same computer meanwhile, on other processors.

**The files.** `orders.jsonl` has each order to crash, written before it. Each folder `judged` is what the caller, the machine and the server's console said in a round. `again.txt` is what both judges say today, from these files alone:

    python3 tests/rounds/again.py results/on-0121 --check
