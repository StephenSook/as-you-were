# A crash right after virtax's worker was started again

One round of `tests/rounds/run.py --new-worker`: a machine with callers runs on a virtual server, virtax's worker is started
again while the old connections are open, and when it has found the machine the server's Linux crashes. The outside witness
and both judges are those of the other counted crashes (`tests/rounds/README.md`).

| Round | Build | judge.py | recheck.go | Confirmed numbers on the disk | Silence |
|---|---|---|---|---|---|
| `w7-worker-2` | 35828c8be2ca0dca2aee1b3dc7f6003c5fa35fec | PASS | PASS | 107 of 107 | 1689 ms |

The new worker had found the machine 714 ms before the order to crash. The same run has a round without a crash (PASS) and
one in which virtax restarts the machine in good order, which has to be FAIL, since the machine is another start then.

It is one crash, so it says that this can go well, and not how often. One round was said before it, and one was played. Its
name ends in 2 because the call before it ended before anything was ordered: it had been started outside a network of its
own. A trial of the same round went before it, with PASS as well. It is not counted and not here.

Both judges can be asked again from the files alone. That needs Linux and Go:

    python3 tests/rounds/again.py results/new-worker --check
